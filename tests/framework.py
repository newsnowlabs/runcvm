"""Helpers for RunCVM integration tests written in Python.

The Python counterpart of the helpers in framework.sh, with the same names
and behaviour, for tests where Python aids readability (e.g. orchestration
with several nodes, parsing JSON, deadlines and HTTP checks). Standard library
only.

Usage, in a test directory's executable 'test' file:

    #!/usr/bin/env python3
    import os, sys
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
    import framework as t

    name = t.unique("web")
    t.docker("run", "-d", "--rm", *t.labels(), "--runtime", t.RUNTIME, "--name", name, "alpine", "sleep", "600")
    t.cleanup_container(name)
    t.check("hostname", name, t.docker("exec", name, "hostname").stdout.strip())
    t.finish()
"""

import atexit
import concurrent.futures
import json
import os
import re
import subprocess
import sys
import threading
import time
import traceback

RUN_ID = os.environ.get("RUNCVM_TEST_RUN_ID") or "manual-%d" % os.getpid()
TEST_NAME = os.environ.get("RUNCVM_TEST_NAME") or os.path.basename(os.getcwd())
RUNTIME = os.environ.get("RUNTIME") or "runcvm"
MOCK = os.environ.get("RUNCVM_TEST_MOCK") == "1"
# The container engine whose CLI the tests' docker commands run (see tests/run --engine)
ENGINE = os.environ.get("RUNCVM_TEST_ENGINE") or "docker"
# The exit statuses with which 'docker run' reports that the OCI runtime failed to create the
# container: Docker's 125; Podman's 126, or 127 where the runtime's error names a missing file
RUNTIME_ERROR = (126, 127) if ENGINE == "podman" else (125,)
ACCEL = os.environ.get("RUNCVM_TEST_ACCEL") or None
# Whether to run checks that launch Container/VMs explicitly under software emulation (TCG),
# which are slow on a host with KVM: as RUNCVM_TEST_TCG_CASES says (see tests/run), or, where
# it is unset, with --accel tcg or without /dev/kvm
TCG_CASES = (os.environ["RUNCVM_TEST_TCG_CASES"] == "1" if os.environ.get("RUNCVM_TEST_TCG_CASES")
             else ACCEL == "tcg" or not os.path.exists("/dev/kvm"))
# Whether tests pull the images they boot before using them, refreshing tags that upstream has
# re-pointed (see tests/run --pull)
PULL = os.environ.get("RUNCVM_TEST_PULL") == "1"
# Options for every RunCVM Container/VM, chosen by the runner (see tests/run --vm-env, --vm-cpus
# and --vm-memory): RunCVM settings, as NAME=VALUE, and the VM's size
VM_ENV = (os.environ.get("RUNCVM_TEST_VM_ENV") or "").split()
# The deadline, in seconds, for each 'docker exec', and each 'docker run' not detached (-d), that a
# test runs through these helpers (docker(), check_cmd, expect_exit, wait_for):
# RUNCVM_TEST_EXEC_TIMEOUT, or 60 (300 under TCG). A hung command then fails its check, rather
# than holding the test until the runner's time limit.
EXEC_TIMEOUT = int(os.environ.get("RUNCVM_TEST_EXEC_TIMEOUT") or (300 if ACCEL == "tcg" else 60))
# Such a command taking at least this many seconds is logged, with its time, as a detail line.
SLOW_COMMAND = 10
CPUS = os.environ.get("RUNCVM_TEST_CPUS") or None
MEMORY = os.environ.get("RUNCVM_TEST_MEMORY") or None

# The tests directory: in a source checkout, beside runcvm-scripts; in the installed package,
# /opt/runcvm/tests, beside the package's scripts.
TESTS_DIR = os.path.dirname(os.path.abspath(__file__))

errors = 0
_cleanups = []
# The descriptions of the checks that failed, and an excerpt of each container's logs, kept when
# the container is removed, for failure_excerpts()
_failed = []
_excerpts = {}
_excerpts_lock = threading.Lock()
# Lines kept of each container's logs; containers whose excerpts are logged; characters per line
EXCERPT_LINES = 20
EXCERPT_CONTAINERS = 8
EXCERPT_WIDTH = 300
# The cleanups registered by the current thread's call in parallel(..., remove=True)
_call = threading.local()


def log(msg):
    """Log a message, in the same format as framework.sh's log()."""
    print("> %s" % msg, flush=True)


def log_detail(msg):
    """Log a detail line, as framework.sh's log_detail(): written to the test's log, and to the
    terminal only with 'tests/run --verbose'."""
    print("\x1e> %s" % msg, flush=True)


def unique(name):
    """A Docker object name unique to this run, so runs and tests can proceed concurrently."""
    return re.sub(r"[^a-zA-Z0-9_.-]", "-", "rcvt-%s-%s" % (RUN_ID, name))


def labels():
    """Options labelling a Docker object with this run and test, so the runner can remove leftovers."""
    return ["--label", "runcvm-test.run=%s" % RUN_ID, "--label", "runcvm-test.test=%s" % TEST_NAME]


def vm_opts(size=True):
    """'docker run' options for RunCVM Container/VMs selected by the runner: RunCVM settings
    (VM_ENV), the QEMU acceleration and, unless size is False, the VM's size (CPUS and MEMORY).

    They go before the test's own options, so that a test that sets the same variable or option
    keeps its own value: Docker takes the last --env given for a variable, and the last --cpus or
    --memory. Tests that check the VM's size against its defaults pass size=False.
    """
    opts = ["--env=%s" % e for e in VM_ENV]
    if ACCEL:
        opts.append("--env=RUNCVM_QEMU_ACCEL=%s" % ACCEL)
    if size and CPUS:
        opts.append("--cpus=%s" % CPUS)
    if size and MEMORY:
        opts.append("--memory=%s" % MEMORY)
    return opts


def source_tree():
    """Whether the tests run from a source checkout (the repository's root holding runcvm-scripts
    beside the tests directory), rather than from the installed package's /opt/runcvm/tests."""
    return os.path.isdir(os.path.join(TESTS_DIR, "..", "runcvm-scripts"))


def scripts_dir():
    """RunCVM's scripts, for tests that run or read them without a Container/VM: the checkout's
    runcvm-scripts, from a source tree, or else the package's scripts, beside its tests."""
    return os.path.realpath(os.path.join(TESTS_DIR, "..", "runcvm-scripts" if source_tree() else "scripts"))


def docker(*args, check=False, timeout=None, capture=True, input=None):
    """Run a docker CLI command and return the CompletedProcess (text mode).

    With check=True, raise subprocess.CalledProcessError on a non-zero exit.
    With capture=False, output goes straight to this test's output.
    With input, the text is passed on standard input (e.g. to 'docker run -i').
    With timeout, raise subprocess.TimeoutExpired should the command take longer. Without it,
    'docker exec', and 'docker run' not detached, have EXEC_TIMEOUT, after which the command is
    stopped and its result has exit status 124 (raising subprocess.CalledProcessError with
    check=True), with whatever it had written.
    Should a 'docker start', 'stop' or 'restart' fail, its exit status and output are logged as
    a detail, because tests check only its exit status.
    """
    cmd = ("docker",) + tuple(args)
    if args and args[0] == "rm":
        for name in args[1:]:
            if not name.startswith("-"):
                _keep_excerpt(name)
    out = subprocess.PIPE if capture else None
    if timeout is not None or not _has_deadline(cmd):
        r = subprocess.run(cmd, stdout=out, stderr=subprocess.STDOUT if capture else None,
                           universal_newlines=True, timeout=timeout, input=input)
    else:
        r = _run(cmd, stdout=out, stderr=subprocess.STDOUT if capture else None,
                 universal_newlines=True, input=input)
    if r.returncode != 0 and args and args[0] in ("start", "stop", "restart"):
        log_detail("'%s' exited with status %d%s" % (" ".join(cmd), r.returncode,
                                                     ", writing:" if (r.stdout or "").strip() else ""))
        for line in (r.stdout or "").strip().splitlines():
            log_detail("  " + line)
    if check and r.returncode != 0:
        raise subprocess.CalledProcessError(r.returncode, cmd, r.stdout)
    return r


def _has_deadline(cmd):
    """Whether cmd, an argument list, is a 'docker exec', or a 'docker run' not detached."""
    cmd = list(cmd)
    if cmd[:2] == ["docker", "exec"]:
        return True
    return cmd[:2] == ["docker", "run"] and not any(a in ("-d", "--detach") or a.startswith("--detach=")
                                                    for a in cmd[2:])


def _run(cmd, timeout=None, **kwargs):
    """subprocess.run(cmd, ...), where a 'docker exec', or a 'docker run' not detached, has a
    deadline: timeout, or EXEC_TIMEOUT. Should it pass, the command is stopped, the timeout is
    logged, and the result has exit status 124, with whatever the command had written."""
    if not _has_deadline(cmd):
        return subprocess.run(cmd, timeout=timeout, **kwargs)
    timeout = EXEC_TIMEOUT if timeout is None else timeout
    start = time.time()
    try:
        r = subprocess.run(cmd, timeout=timeout, **kwargs)
        if time.time() - start >= SLOW_COMMAND:
            log_detail("Took %.0fs: %s" % (time.time() - start, " ".join(cmd)))
        return r
    except subprocess.TimeoutExpired as e:
        log("Timed out after %ds: %s" % (timeout, " ".join(cmd)))
        out = e.stdout
        if isinstance(out, bytes) and kwargs.get("universal_newlines"):
            out = out.decode(errors="replace")
        return subprocess.CompletedProcess(cmd, 124, out if out is not None else
                                           ("" if kwargs.get("universal_newlines") else None))


def parallel(func, items, jobs=None, remove=False):
    """Return [func(item) for item in items], running up to 'jobs' calls at once.

    For tests made of many independent cases, each launching its own
    Container/VM. 'jobs' defaults to RUNCVM_TEST_JOBS, or 3. Results keep the
    order of 'items'; record checks from the results afterwards, in this
    thread, so that the log stays in order.

    With remove=True, the containers and volumes that a call registers with
    cleanup_container and cleanup_volume (in its own thread) are removed as
    soon as it returns, so that no more than 'jobs' of the cases' Container/VMs
    run at once. Its result must then hold all that the checks need.

    Every call runs to its end, even if another raises. If any call raises, parallel() logs the
    item and the exception's traceback for each such call, and records a failed check that
    names the item, after all the calls have ended. Then it raises the first such call's
    exception, which ends the test. A test that must make its checks for the other items as well
    catches the exception in func, and returns a result that the checks can see as a failure.
    """
    jobs = jobs or int(os.environ.get("RUNCVM_TEST_JOBS") or 3)

    def call(item):
        if not remove:
            return func(item)
        _call.cleanups = []
        try:
            return func(item)
        finally:
            _remove(_call.cleanups)
            _call.cleanups = None

    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, jobs)) as pool:
        futures = [pool.submit(call, item) for item in items]
    failed = [(item, f.exception()) for item, f in zip(items, futures) if f.exception() is not None]
    for item, e in failed:
        name = repr(item) if len(repr(item)) <= 80 else repr(item)[:77] + "..."
        log("parallel: the call for %s raised:\n%s"
            % (name, "".join(traceback.format_exception(type(e), e, e.__traceback__)).rstrip()))
        check("parallel: the call for %s returns" % name, "a result", "%s: %s" % (type(e).__name__, e))
    if failed:
        raise failed[0][1]
    return [f.result() for f in futures]


# Substrings of a failed 'docker pull' (or 'docker run' with a lazy pull) that mark the failure as
# the registry being unreachable or erroring, rather than the image being absent or the daemon
# rejecting it. A test treats these as a reason to skip, not to fail, since they say nothing about
# RunCVM: a public registry's 5xx, a rate limit, or a network fault is not a defect under test.
# Matched case-insensitively. The list is deliberately a whitelist of transport/availability
# symptoms: 'manifest unknown', 'not found', 'unauthorized', 'denied' and the like are real errors
# a test must still surface, so they are absent and stay failures.
REGISTRY_UNAVAILABLE_SIGNATURES = (
    "received unexpected http status: 5",   # 5xx from the registry (e.g. 500, 502, 503, 504)
    "500 internal server error",
    "502 bad gateway",
    "503 service unavailable",
    "504 gateway time",
    "download failed after attempts=",       # the daemon retried a blob and gave up
    "error pulling image configuration",     # the config blob could not be fetched
    "toomanyrequests",                       # a registry rate limit (e.g. Docker Hub)
    "too many requests",
    "tls handshake timeout",
    "i/o timeout",
    "context deadline exceeded",
    "client.timeout exceeded",
    "connection refused",
    "connection reset by peer",
    "no route to host",
    "network is unreachable",
    "temporary failure in name resolution",
    "server misbehaving",
    "unexpected eof",
)


def registry_unavailable(output):
    """Whether 'output' (a docker command's combined output) shows that an image could not be
    pulled because the registry was unreachable or erroring, as opposed to the image being absent
    or rejected. Lets a test skip, rather than fail, a case lost to a transient registry fault."""
    if not output:
        return False
    low = output.lower()
    return any(sig in low for sig in REGISTRY_UNAVAILABLE_SIGNATURES)


PULL_TIMEOUT = 600


def pull_images(images):
    """Pull each image that the host lacks, or with --pull (RUNCVM_TEST_PULL=1) each image, so that
    the test boots what each tag points to upstream now. Records a check for each image pulled. The
    pulls run before the test's Container/VMs start, each with its own deadline (PULL_TIMEOUT), so
    that a slow registry does not count against a Container/VM's time to boot; a test then runs its
    Container/VMs with --pull=never. A pull that fails only because the registry is unavailable
    (see registry_unavailable), or that does not finish by its deadline, is recorded as a skip, not
    a failure. Returns the images that the host does not have after the pulls, for the test to skip
    the cases that need them."""
    images = list(dict.fromkeys(images))
    if not PULL:
        images = [i for i in images if docker("image", "inspect", i).returncode != 0]

    def pull(image):
        start = time.monotonic()
        try:
            # Without -q, the output shows the pull's progress, which the log keeps if it fails.
            r = docker("pull", image, timeout=PULL_TIMEOUT)
            log_detail("pull of %s: exit status %d after %ds" % (image, r.returncode, time.monotonic() - start))
            return r
        except subprocess.TimeoutExpired as e:
            out = e.stdout or ""
            if isinstance(out, bytes):
                out = out.decode(errors="replace")
            return subprocess.CompletedProcess(e.cmd, 124, "timed out after %ds; output so far:\n%s"
                                               % (PULL_TIMEOUT, out))

    missing = []
    for image, r in zip(images, parallel(pull, images)):
        if r.returncode == 124:
            skip_check("pulled %s" % image, "registry did not finish within %ds" % PULL_TIMEOUT)
        elif r.returncode != 0 and registry_unavailable(r.stdout):
            skip_check("pulled %s" % image, "registry unavailable")
        else:
            check("pulled %s" % image, 0, r.returncode)
        if r.returncode != 0:
            log(r.stdout)
            if docker("image", "inspect", image).returncode != 0:
                missing.append(image)
    return missing


# The name that dns_server's DNS server answers, and the address it gives.
DNS_TEST_NAME = "dnstest.example"
DNS_TEST_ADDR = "192.0.2.7"


def dns_server(name, *opts):
    """Start a plain container named 'name' that serves DNS on port 53, with 'docker run' options
    'opts' (e.g. '--network', '--ip'). It runs the RunCVM package's dnsmasq, from /opt/runcvm, so
    the test downloads nothing. It answers DNS_TEST_NAME with DNS_TEST_ADDR, and resolves no other
    name. Registers the container for removal. Returns whether it started and answers."""
    cleanup_container(name)
    r = docker("run", "-d", "--name", name, *labels(), *opts,
               "-v", "/opt/runcvm:/.runcvm/guest:ro", "alpine",
               "/.runcvm/guest/usr/sbin/dnsmasq", "-C", "/dev/null", "-k", "-u", "root", "--no-resolv",
               "--no-hosts", "--address=/%s/%s" % (DNS_TEST_NAME, DNS_TEST_ADDR))
    if r.returncode != 0:
        log("%s: docker run failed: %s" % (name, r.stdout.strip()))
        return False
    return wait_for("%s to answer DNS" % name, 30, lambda: DNS_TEST_ADDR in docker(
        "exec", name, "nslookup", DNS_TEST_NAME, "127.0.0.1").stdout)


def record_result(status, desc):
    """Record a sub-result (PASS, FAIL or SKIP) for the runner's TAP and JUnit output."""
    path = os.environ.get("RUNCVM_TEST_CHECKS")
    if path:
        with open(path, "a") as f:
            f.write("%s\t%s\n" % (status, desc.replace("\n", " ")))


def param(key, value):
    """Record a parameter of this test run (e.g. 'init', 'yes') in the results."""
    path = os.environ.get("RUNCVM_TEST_PARAMS")
    if path:
        with open(path, "a") as f:
            f.write("%s\t%s\n" % (key, value))


def check(desc, expected, actual, context=None):
    """Compare two values; log and record the result; count failures. Returns True on a pass.

    context, if given, is text (e.g. a command's output) that explains a failure, or a callable
    that returns it: on a failure, its last lines are logged after the result."""
    if actual == expected:
        log("%s: expected and received %r - PASS" % (desc, actual))
        record_result("PASS", desc)
        return True
    log("%s: expected %r, but got %r - FAIL" % (desc, expected, actual))
    record_result("FAIL", desc)
    _fail(desc)
    if context is not None:
        try:
            text = context() if callable(context) else context
        except Exception as e:  # a failure to explain the failure must not end the test
            text = "(not available: %s: %s)" % (type(e).__name__, e)
        log_excerpt("%s: context" % desc, text)
    return False


def _fail(desc):
    global errors
    errors += 1
    _failed.append(desc)


def log_excerpt(title, text, lines=30):
    """Log the last 'lines' lines of text (e.g. a command's output) under a title, each line
    indented and shortened to EXCERPT_WIDTH characters."""
    text = text.decode(errors="replace") if isinstance(text, bytes) else str(text or "")
    all_lines = text.rstrip().splitlines()
    log("%s%s:" % (title, " (last %d of %d lines)" % (lines, len(all_lines)) if len(all_lines) > lines else ""))
    for line in all_lines[-lines:] or ["(none)"]:
        print(">   | %s" % (line if len(line) <= EXCERPT_WIDTH else line[:EXCERPT_WIDTH] + "..."), flush=True)


def skip_check(desc, reason):
    """Record one sub-result as skipped (not passed, not failed, not counted as an error), e.g. a
    case lost to a transient registry fault (see registry_unavailable). Unlike skip(), this skips
    the single check named by 'desc', not the whole test, so a test's other cases still run."""
    log("%s: SKIP (%s)" % (desc, reason))
    record_result("SKIP", desc)


def check_cmd(desc, cmd):
    """Pass if cmd (a callable returning truthy, or an argument list run as a command) succeeds."""
    if callable(cmd):
        ok = bool(cmd())
    else:
        ok = _run(cmd).returncode == 0
    log("%s - %s" % (desc, "PASS" if ok else "FAIL"))
    record_result("PASS" if ok else "FAIL", desc)
    if not ok:
        _fail(desc)
    return ok


def expect_exit(desc, expected, cmd):
    """Run cmd (an argument list, typically ['docker', 'run', ...]) and check its exit status."""
    rc = _run(cmd).returncode
    return check("%s (exit status)" % desc, expected, rc)


def wait_for(desc, timeout, cmd, interval=1):
    """Poll cmd (callable or argument list) until it succeeds, or give up after timeout seconds."""
    deadline = time.time() + timeout
    last = None
    while True:
        if callable(cmd):
            ok = bool(cmd())
        else:
            # Each attempt has the time left as its deadline (at least a second), at most EXEC_TIMEOUT
            remaining = max(1, min(EXEC_TIMEOUT, deadline - time.time()))
            try:
                r = _run(cmd, timeout=remaining, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                         universal_newlines=True, errors="replace")
                ok = r.returncode == 0
                last = "exit status %d\n%s" % (r.returncode, r.stdout or "")
            except subprocess.TimeoutExpired:
                ok = False
                last = "timed out"
        if ok:
            log("Ready: %s" % desc)
            return True
        if time.time() >= deadline:
            log("Timed out after %ss waiting for: %s" % (timeout, desc))
            if last is not None:
                log_excerpt("The last attempt (%s)" % " ".join(cmd), last, lines=10)
            return False
        time.sleep(interval)


def wait_for_exec(container, timeout):
    """Wait until 'docker exec' into container works (for RunCVM: the VM's exec channel is up)."""
    return wait_for("'docker exec' into %s" % container, timeout, ["docker", "exec", container, "true"])


def volume_create(name):
    """Create a labelled Docker volume (e.g. for a workload to write results to)."""
    docker("volume", "create", *labels(), name, check=True)
    cleanup_volume(name)


def volume_read(volume, path):
    """Return a file's contents from a volume, read with a standard (runc) helper container."""
    r = docker("run", "--rm", "--runtime=runc", "--network=none", *labels(), "-v", "%s:/v:ro" % volume,
               "alpine", "cat", "/v/%s" % path)
    return r.stdout if r.returncode == 0 else None


def host_processes(name):
    """The processes of container NAME, as [(pid, args)], each by its PID on the host, as
    proc_status and /proc read it; [] if they could not be listed. Docker's 'top' gives host PIDs,
    Podman's those in the container's own PID namespace unless asked for 'hpid'."""
    r = docker("top", name, *(["hpid", "args"] if ENGINE == "podman" else ["-eo", "pid,args"]))
    if r.returncode != 0:
        return []
    procs = []
    for line in r.stdout.splitlines()[1:]:
        pid, _, args = line.strip().partition(" ")
        if pid.isdigit():
            procs.append((pid, args.strip()))
    return procs


def proc_status(pid):
    """The fields of /proc/PID/status on the host, as {name: value string}; {} if unreadable."""
    fields = {}
    try:
        with open("/proc/%s/status" % pid) as f:
            for line in f:
                key, sep, value = line.partition(":")
                if sep:
                    fields[key] = value.strip()
    except OSError:
        pass
    return fields


def bundle_config(name):
    """The OCI configuration (config.json) of container NAME's bundle, as a dict, or None if it
    could not be read. It is read, as root, through a short-lived standard (runc) container with
    the host's process namespace: under Docker, from containerd's state (where Docker uses a system
    containerd, or runs its own); under Podman, from the path Podman gives, in its storage."""
    if ENGINE == "podman":
        r = docker("inspect", "-f", "{{.OCIConfigPath}}", name)
        path = r.stdout.strip()
        if r.returncode != 0 or not re.fullmatch(r"/[^\n]*/config\.json", path):
            return None
        paths = ["/proc/1/root" + path]
    else:
        r = docker("inspect", "-f", "{{.Id}}", name)
        cid = r.stdout.strip()
        if r.returncode != 0 or not re.fullmatch(r"[0-9a-f]{64}", cid):
            return None
        paths = ["/proc/1/root/run/containerd/io.containerd.runtime.v2.task/moby/%s/config.json" % cid,
                 "/proc/1/root/run/docker/containerd/daemon/io.containerd.runtime.v2.task/moby/%s/config.json" % cid]
    r = docker("run", "--rm", "--name", unique("bundle-" + name), *labels(), "--runtime=runc",
               "--privileged", "--pid=host", "alpine", "sh", "-c",
               'for f in "$@"; do [ -f "$f" ] && exec cat "$f"; done; exit 1', "sh", *paths)
    if r.returncode != 0:
        return None
    try:
        return json.loads(r.stdout)
    except ValueError:
        return None


def _register(kind, name):
    _cleanups.append((kind, name))
    if kind in ("container", "volume") and getattr(_call, "cleanups", None) is not None:
        _call.cleanups.append((kind, name))


def cleanup_container(name):
    """Remove the named container when the test exits (or, in parallel(..., remove=True), when
    the call that registers it returns)."""
    _register("container", name)


def cleanup_network(name):
    """Remove the named network when the test exits."""
    _register("network", name)


def cleanup_volume(name):
    """Remove the named volume when the test exits (or, in parallel(..., remove=True), when the
    call that registers it returns)."""
    _register("volume", name)


def cleanup_image(name):
    """Remove the named image (e.g. one built or committed by the test) when the test exits."""
    _register("image", name)


def _remove(cleanups):
    """Remove the given (kind, name) objects: containers, then networks, volumes and images, each
    kind in the reverse order of registration. Removing one already gone does no harm."""
    order = {"container": 0, "network": 1, "volume": 2, "image": 3}
    for kind, name in sorted(reversed(cleanups), key=lambda c: order[c[0]]):
        if kind == "container":
            docker("rm", "-fv", name)
        elif kind == "network":
            docker("network", "rm", name)
        elif kind == "volume":
            docker("volume", "rm", "-f", name)
        else:
            docker("image", "rm", "-f", name)


def cleanup():
    """Remove registered containers, then networks, volumes and images (also run automatically at exit)."""
    _remove(_cleanups)
    del _cleanups[:]


def _keep_excerpt(name):
    """Keep the state and the last EXCERPT_LINES lines of the logs of the container, if it exists,
    before it is removed, for failure_excerpts()."""
    state = subprocess.run(("docker", "inspect", "-f",
                            "{{.State.Status}}, exit status {{.State.ExitCode}}, OOM-killed {{.State.OOMKilled}}"
                            "{{if .State.Error}}, error: {{.State.Error}}{{end}}", name),
                           stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, universal_newlines=True,
                           errors="replace")
    if state.returncode != 0:
        return
    logs = subprocess.run(("docker", "logs", "--tail", str(EXCERPT_LINES), name), stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, universal_newlines=True, errors="replace")
    with _excerpts_lock:
        _excerpts[name] = (state.stdout.strip(), logs.stdout)


_uncaught = []
_excepthook = sys.excepthook


def _note_uncaught(*exc_info):
    _uncaught.append(exc_info[0])
    _excepthook(*exc_info)


sys.excepthook = _note_uncaught


def failure_excerpts():
    """If the test has failed, log the state and the end of the logs of the containers that the
    failed checks name (each container's name without its unique() prefix, as a word in a check's
    description), or of every container if they name none; at most EXCERPT_CONTAINERS. Run at
    exit, after cleanup()."""
    if not (_failed or _uncaught) or not _excerpts:
        return
    prefix = unique("")
    short = {name: name[len(prefix):] if name.startswith(prefix) else name for name in _excerpts}
    named = [n for n in _excerpts if any(re.search(r"(?<![\w-])%s(?![\w-])" % re.escape(short[n]), d)
                                         for d in _failed)]
    chosen = named or list(_excerpts)
    log("The test failed: the state and logs of %s%s" % (
        "the containers that its failed checks name" if named else "its containers",
        " (%d of %d)" % (EXCERPT_CONTAINERS, len(chosen)) if len(chosen) > EXCERPT_CONTAINERS else ""))
    for name in chosen[:EXCERPT_CONTAINERS]:
        state, logs = _excerpts[name]
        log_excerpt("%s (%s): its logs" % (short[name], state), logs, lines=EXCERPT_LINES)


# Run at exit in the reverse order of registration: cleanup(), which keeps the excerpts, first.
atexit.register(failure_excerpts)
atexit.register(cleanup)


def skip(reason):
    """End the test as skipped (exit 77), e.g. when a prerequisite is absent."""
    log("SKIP: %s" % reason)
    sys.exit(77)


def finish():
    """End the test: exit 0 if no checks failed, else 1."""
    log("Tests completed with %d errors" % errors)
    sys.exit(0 if errors == 0 else 1)
