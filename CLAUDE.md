# Repo Notes

RunCVM is an OCI runtime that launches standard container images as VMs. `README.md` documents
its options, architecture and limitations; read its "How RunCVM works" section before changing
the runtime or the scripts.

- `runcvm-scripts/runcvm-runtime` wraps `runc` and intercepts only `create`, `exec` and
  `update` (from which it removes memory and CPU resources, which take effect at the next
  `create`); everything else passes straight through.
- `runcvm-ctr-*` scripts run in the container, before and alongside QEMU; `runcvm-vm-*` scripts
  run inside the VM. Both run under the RunCVM package's own bash and tools in
  `/.runcvm/guest` (a read-only bind of `/opt/runcvm`), never the image's.
  `runcvm-ctr-defaults`, sourced by both, defines shared defaults and wraps the tools they use.
- `runcvm-runtime` runs on the host, but uses only bash's builtins and RunCVM's own tools (its
  `jq` and `busybox` functions, which run them with RunCVM's loader), and the host's `runc`,
  which it wraps. Its `PATH` names no existing directory, so that any other command fails the operation
  (`command_not_found_handle`).
- `runcvm-runtime` reports errors with `error()`, which writes them to the log file the caller
  passes with `--log`: containerd shows users only what is written there, not the runtime's
  stderr.
- The variable list in `clean_env` and the command list in `create_aliases`
  (`runcvm-ctr-defaults`) hold one name per line, sorted, so that changes merge cleanly; keep
  them that way.
- `/.runcvm` is a root-only tmpfs (`mode=700`) inside each container; its contents are
  RunCVM's private state, not part of the workload's filesystem. The VM sees it read-only,
  except `/.runcvm/vm`, where the VM writes. The container's scripts must treat every file in
  `/.runcvm/vm` as untrusted: never source it, check a value before any arithmetic, and read
  only regular files.
- Where a script runs under `pipefail` (`runcvm-ctr-qemu`, and `tests/env/Dockerfile`'s `RUN`
  steps), a pipeline whose status matters must end in a command that reads all its input: not
  `grep -q`, `-m` or `-l`, `head`, `sed`'s `q`, `awk`'s `exit` or a single `read`, which can
  exit first and leave the writer killed by SIGPIPE, failing the pipeline at random; the same
  holds for such a reader anywhere in a pipeline. Use e.g. `grep ... >/dev/null`.
  `tests/43-pipefail-readers` checks every file in the repository that turns on `pipefail`.

## Building, installing and testing

- `./build/build.sh` builds the `newsnowlabs/runcvm` image (BuildKit, several minutes);
  `runcvm-scripts/runcvm-install-runtime.sh` installs it to `/opt/runcvm` and registers the
  runtime with Docker. Installation elsewhere than `/opt/runcvm` is unsupported.
- Changes confined to `runcvm-scripts/` can be tried without a rebuild by copying the scripts
  into `/opt/runcvm/scripts/`. They take effect for Container/VMs created afterwards — on that
  host, for every user of RunCVM, so do this only on a development or test host. After changing
  a system call list in `runcvm-scripts/seccomp/`, also run
  `sudo build-utils/make-seccomp-profile.sh` to rebuild `/opt/runcvm/scripts/seccomp/profile.json`
  and `engine-plus.json` from the copied lists.
- `.github/shellcheck` runs ShellCheck, at warning severity, on every shell script: those with a
  sh or bash shebang, and those that start with a `# shellcheck shell=` directive. It leaves out
  `build-utils/make-bundelf-bundle.sh`, which is BundELF's. Run it before each push that changes a
  shell script, and always before you mark a pull request ready: an error or a warning fails CI
  before the build and the tests, and the commit that fixes it needs a full CI run of its own. If
  a warning does not apply, put a `# shellcheck disable=<code> # <reason>` directive before the
  command.
- RunCVM needs KVM (`/dev/kvm`). CI (`.github/workflows/ci.yml`) runs
  the tests in real Container/VMs under KVM: GitHub's x86-64 runners provide nested KVM, and
  its AWS job runs the arm64 tests on an AWS metal host. The integration tests need a Docker daemon with the `runcvm`
  runtime registered. Check what the current environment has before choosing what to test, and
  say plainly in any report what could not be tested there (e.g. "not tested on KVM", "not
  tested with Podman").

Only as a last resort, in an environment without KVM (e.g. a cloud
  coding environment), run the tests with `tests/run --accel tcg`, under QEMU's software
  emulation, however: each Container/VM takes tens of seconds to start; tests that require `kvm` are
  skipped; and some kernels cannot boot under software emulation, leading Container/VMs that use them to fail to launch.

## Integration tests

- `tests/run` runs the suite: `--tier core|extended|all`, or tests by name or pattern; `--list`
  shows what would run. It exits non-zero if any test fails or times out, and writes logs, TAP,
  JUnit and JSON results to `--results` (default `${TMPDIR:-/tmp}/runcvm-tests/<run id>`).
  Its docstring is the reference for options, test metadata and exit codes. The results files
  are rewritten before and after each test, so they show a run's progress, and a run survives
  its terminal going away (SIGHUP is ignored); SIGINT or SIGTERM stops it, writing the results
  so far.
- The package ships the tests, as `/opt/runcvm/tests` (`/opt/runcvm/tests/run`), so a host can
  run those matching its installed RunCVM; the runner records the installed package's
  `VERSION` in its results. A test that runs or reads RunCVM's scripts without a VM finds them
  with the framework helper `scripts_dir`, which works from a checkout and from the package
  alike; nothing a test does may write into its own directory.
- `tests/run --mock` (stand-in mode) runs the tests with `runc` in place of RunCVM, skipping
  those that require real VMs. Use it to develop tests and the runner where RunCVM can't run.
- `tests/run --engine podman` runs the tests with rootful Podman in place of Docker, through a
  `docker` command (`tests/engines/podman/docker`) that runs Podman's Docker-compatible CLI;
  RunCVM must be registered with Podman (`runcvm-install-runtime.sh` does so where Podman is
  installed, in `/etc/containers/containers.conf.d/runcvm.conf`), as L1 (`tests/env`) has it. Tests that depend on Docker-specific behaviour may fail under Podman.
  `RUNCVM_TEST_PODMAN` names the Podman executable the wrapper runs (default `podman`), e.g. a
  script running another Podman installation with its own configuration; the results record
  the engine and (unless `--no-preflight`) its version.
  `tests/engines/podman/install-static` installs the static Podman builds pinned in
  `tests/engines/podman/static-versions` beside the host's Podman, each with its own
  configuration and storage, and run by `/usr/local/sbin/podman-<version>`.
- After changing `tests/run`, `tests/framework.sh` or `tests/framework.py`, run
  `tests/selftest/run-selftest` (no Docker needed), and with `--docker` where a Docker daemon
  is available.

### Writing tests

- A test is a directory under `tests/` holding an executable `test` file, in bash or Python:
  exit 0 to pass, 77 to skip (after logging `SKIP: <reason>`), anything else to fail. Optional
  files `tier` (`core` or `extended`), `timeout` (seconds) and `requires` (`vm`, `kvm`,
  `ipv6`, `docker` (the engine is Docker), `docker>=<major>.<minor>`, `runcvm-package`)
  describe it to the runner. Numbering follows the tier: `1x` core, `5x` extended.
- Use the helpers in `tests/framework.sh` or `tests/framework.py` (same names in both):
  `unique` for every Docker object name and `labels` on every object created, so that runs can
  proceed concurrently and the runner can remove leftovers; `vm_opts` on every RunCVM
  Container/VM; `check`, `check_cmd` and `expect_exit` for results; `wait_for` and
  `wait_for_exec` for every wait, so nothing waits without a deadline (the helpers, and bash's
  `docker` once `framework.sh` is sourced, give each `docker exec`, and each `docker run` not
  detached, the deadline `RUNCVM_TEST_EXEC_TIMEOUT`; a test that runs docker through `subprocess`
  itself passes a timeout); `log_detail` for
  step-by-step progress (e.g. each of many requests' outcomes), which goes to the test's log,
  and to the terminal only with `tests/run --verbose`; `host_processes`, `proc_status` and `bundle_config`
  (Python) to list a container's processes by their host PIDs, read a host process's
  `/proc/<pid>/status` and read a container's OCI configuration, under Docker or Podman;
  `parallel` (Python) to run independent cases at once, with `remove=True` to remove each
  case's Container/VMs and volumes as soon as its call returns, so that no more than
  `RUNCVM_TEST_JOBS` cases' VMs run at once (leave `jobs` to `RUNCVM_TEST_JOBS`, except where a
  case's VMs must run together); `skip` and `finish` to end.
- Pass `vm_opts` before a test's own `docker run` options, so that a test's own `--env`,
  `--cpus` or `--memory` overrides the runner's (`tests/run --vm-env`, `--vm-cpus`,
  `--vm-memory`); a test that checks the VM's size against its defaults uses
  `vm_opts(size=False)` (`vm_opts --no-size` in bash).
- Tests must not download anything at run time beyond pulling images: containers on Docker
  networks may have no outbound access in sandboxed or CI environments.
- Where behaviour should be the same with and without `--init`, test both, recording the mode
  with `param`.

## Language

Use British English spelling in docs, code comments, commit messages and PR descriptions
(e.g. "behaviour", "initialise", "licence" as a noun).

## Writing style: Simplified Technical English

Write `README.md` and the files in `docs/` with the writing rules of ASD-STE100, the
Simplified Technical English standard. The aim is the least effort for the reader. Apply these rules to text that
you add or change. It is not necessary to rewrite other text in the same change.

- **One name for each thing.** Use the same name for an item each time. Do not use synonyms.
  For example, use "Container/VM" for a container that RunCVM runs as a VM. Use the full path
  of a file, such as `/etc/default/runcvm`, not "the host setting file".
- **Short sentences.** Write one idea in each sentence. Aim for 20 words or fewer in an
  instruction and 25 words or fewer in a description. These are targets, not limits. A
  sentence can be longer if it names many literal items, such as option values or file names.
  If a sentence is long for another reason, split it or use a list.
- **Parentheses and semicolons.** A parenthesis can hold a short phrase of about five words or
  fewer, such as an alias, a default or a value. It cannot hold a clause, a condition, an
  exception or a warning. The sentence must be complete and correct without it. Use semicolons
  only to separate the items of a short inline series that a colon introduces, where no item
  could be a sentence on its own. In all other cases, write a separate sentence or a list.
- **Short paragraphs.** Write one topic in each paragraph. Aim for six sentences or fewer.
- **Instructions and descriptions are different.**
  - An instruction tells the reader to do an action. Use the imperative: "Add
    `--runtime=runcvm`."
  - A description gives a fact. Use a statement: "RunCVM starts `dnsmasq`."
  - Do not write a description as an instruction.
- **Required, forbidden and not necessary are different.** Use the correct form:
  - required: "Add `--runtime=runcvm`.";
  - forbidden: "Do not use `--network=host`.";
  - not necessary: "It is not necessary to change the image."
  - Do not use "Do not …" for an action that is only not necessary.
- **One action in each step.** In a procedure, write one action in each numbered step. If two
  actions must occur at the same time, put them in one step.
- **Active voice and concrete verbs.** Write who or what does the action: "Podman kills the
  Container/VM", not "the Container/VM is killed". Use verbs such as "run", "set", "remove"
  and "start". Do not use vague verbs such as "handle", "deal with" or "proceed".
- **Condition first.** Put a condition before the action: "If the Container/VM uses
  `127.0.0.11`, RunCVM starts `dnsmasq`."
- **Warnings.** Start a warning with the instruction, then give the reason.
- **Articles.** Keep "the", "a" and "an". Do not remove them to make a sentence shorter.
- **Technical names.** Names of commands, files, options, variables and products are
  permitted. Put them in code format where they are literal text.

Do not use the ASD-STE100 dictionary of approved words. Use normal technical English words,
but give each word only one meaning in a document.

## Writing code and commit comments

Code comments and commit messages must **strictly** describe the current code's behaviour as
if the current code had been the intended end-state all along — never as a diff against, or a
retelling of the journey from, what came before. Strictly avoid narrative about: previous/prior
behaviour ("used to do X", "the old version had Y", "no longer Z"); the process that produced
the change ("refactored to...", "switched from...to...", "fixed a bug where..."); or things
tested/verified along the way ("confirmed live", "tested via...", "verified that..."). None of
that describes what the code *is* — it describes how it got there, and it rots the moment the
prior state is no longer live in anyone's head.

The **only** exception: documenting a specific edge case the current code depends on, where
*without* that documentation there's a real risk a future change silently regresses it — e.g. a
non-obvious kernel/QEMU/Docker quirk, an ordering requirement, or an external contract the code
must keep satisfying. Even then, phrase it as a property of the current code ("X must happen
before Y, because Z" / "must stay a `<foo>` because the caller assumes..."), not as an account of
the bug that revealed it or how it was fixed.

This applies everywhere — inline code comments, doc comments, docs, and commit messages alike.
See "Commit messages" below for the specific, narrower case of branch-provenance/lineage
narrative. Testing done for a change belongs in its pull request description, not in the code
or the commit message.

Scope: this repo only — other repos have their own conventions; don't apply this rule there,
and don't edit their docs when sweeping this one.

## Repo scope: reference only this repo's own files

Docs, code comments and commit messages here should reference only files within this repo —
never a file that happens to exist elsewhere in the workspace (another checked-out repo, a
sibling directory, a scratch or plan file), whatever it is. If something relevant lives outside
this repo, incorporate the point that's actually relevant here directly, in this repo's own
words, rather than gesturing at such non-repo files. Public upstream projects (QEMU, Docker,
Alpine aports, BundELF) may be named, with a URL where useful.

## Sweep for violations of the rules above before committing

Before committing non-trivial work, and always before a branch is merged to `main`, run a
compliance sweep of the changed files against the rules above: British English; the
Simplified Technical English rules, for `README.md` and `docs/`; no narrative history in docs
or comments; reference only this repo's own files; PR descriptions and commit
messages clear and self-contained, i.e. understandable by a reader who has only the
repository and the pull request (not the conversation, plan or branch history that produced
them).

Use disposable Haiku subagents, parallelised by area if appropriate, to read full files into
their context and judge them by a direct semantic reading — not grep/rg keyword search, which
misses paraphrased narrative and can only catch an external reference whose name is already
known in advance — then submit only a compact findings report (file:line, the text, which
rule, a one-line reason). Reserve a stronger model for adjudicating findings the sweep flags
as uncertain. Exclude vendored, generated and binary content.

- **Sweep `main` separately.** Violations already on `main`, in files a branch never touches,
  are fixed in their own small pull request rather than folded into an unrelated branch.
- **Where the fixes land.** Gather sweep fixes into one dedicated commit (per branch), rather
  than distributing each fix to the commit that introduced it.

## Commit authorship

Every commit's **Author** must be the real human contributor — never
`Claude <noreply@anthropic.com>`. Credit Claude via a `Co-Authored-By:` trailer instead, and
add no other Claude-related trailers or links: in particular, no `Claude-Session:` trailer
(a session link is meaningless to anyone else reading the history). In a
fresh environment, check `git config user.name` and `user.email` before the first commit, and
ask for the contributor's identity if it isn't set to it. Fix an unpushed bad-author commit
with `git commit --amend --author=...`; never rewrite one that's already shared without
explicit sign-off.

## Commit messages

Keep commit messages that land on `main` focused on the current change's *why* — not the
branch's own process history. Drop provenance/lineage narrative that becomes stale or
unreachable once the source branch is deleted, e.g. "Originally authored on `<branch>` (commit
`<hash>`)" or "Rebased directly onto main, reconciling with...". A `Raw-History:` trailer (see
below) is for genuine squash-rewrites, where it points at the one place the discarded pre-squash
history survives; a straight rebase that keeps each commit's own message and hash needs no such
trailer, since nothing is being discarded.

Format: a subject line of at most about 72 characters, in the imperative or as a
`<component>: <summary>` (e.g. `runcvm-runtime: ...`, `tests: ...`); a blank line; a body
wrapped at 72 columns explaining what the change does and why, with user-visible options and
behaviour stated explicitly.

Pull request descriptions, unlike commit messages, are not hard-wrapped: write each paragraph
and list item as a single line. GitHub renders a line break within a paragraph or list item in
a description as a visible break, so wrapped text displays as ragged, broken lines.

A pull request's test steps go in one `bash` code block, which can be copied and run as a
whole. Announce each step with `echo`, and after each command whose outcome matters, `echo`
its exit status alongside the status expected, e.g.
`echo "=== second run exit status: $? (expect 1)"`, so that the output makes sense when pasted
back. Don't use `set -e`: chain with `&&` each step that is meaningless or unsafe after an
earlier one fails (e.g. a test run after its setup), and leave independent steps unchained, so
they run regardless.

A pull request may be raised while its tests are still running. Its description then says which
results are pending; as they come in, record them there, and push any fixes they call for to
the branch.

## Merging to `main`

`main` takes only clean commits. Every pull request lands by squash merge, with a commit
message written for `main` (not GitHub's default concatenation of the branch's commit
subjects), its subject ending in the pull request's number (e.g. `(#60)`). Before merging a
branch with more than one commit, preserve its history with a tag,
`git tag raw/<branch> origin/<branch> && git push origin raw/<branch>`, and end the squash
message with a trailer citing it:
```
Raw-History: raw/<branch> (<original-tip-short-hash>)
```

Once the changes in a pull request whose branch has more than one commit are complete (its
tests may still be running), its description ends with a "Squash commit message" section, for
use when it is squash-merged. The section
holds the subject and body in a fenced block, which keeps the body's 72-column wrapping. They
follow the rules in "Commit messages", with the subject ending in the pull request's number
(e.g. `(#60)`) as GitHub's own squash subjects do, and the body ending with the
`Raw-History:` trailer for the branch's tip and any `Co-Authored-By:` trailers. The message
describes the pull request's final diff against its base, not the branch's commits one by
one, and is updated whenever the branch changes.

### Stacked pull requests

When one pull request's branch is based on another's, update the dependent branch by merging
the base branch into it, not by rebasing, while both are open. Once the base lands on `main`,
merge `main` into the dependent branch (the squashed content is identical, so this resolves
cleanly) and retarget its pull request to `main`; its squash then contains only its own
change.

## Checking whether a branch already landed

Before concluding a **multi-commit** branch is unmerged, check for the `Raw-History:` trailer
— a squash-merged branch won't show up via a plain `git diff` or
`git merge-base --is-ancestor` check:

```sh
git log origin/main --format='%H %s' | while read hash subject; do
  raw=$(git show -s --format='%B' "$hash" | grep -oP 'Raw-History:\s*\K.*')
  [ -n "$raw" ] && echo "$hash  $subject  ::  $raw"
done
```

A single-commit branch carries no trailer; check whether its content is already on `main`.

## Messaging other Claude sessions

Messages between Claude sessions (e.g. one testing on another host) are fire-and-forget: a
successful send does not show that the message arrived, and a recipient otherwise replies only
once it has finished the work the message asks for, which may take hours. To tell a lost
message from one still being worked on:

- **Sending.** Give each message a first line that identifies it (e.g. "PR #171 spot test on
  arm64"), and ask the recipient to acknowledge receipt immediately, before acting on the rest
  of the message. This includes a message reporting results, so that its sender knows they
  arrived; only an acknowledgement itself asks for none.
- **Receiving.** When a message asks for an acknowledgement, send it first, before any other
  work on the message: name the message by its first line, and say whether you will act on it,
  and if not, why. Then do the work, and send the results as a separate message.
- **No acknowledgement.** Where none arrives by the recipient's next reply, or within a few
  minutes of a recipient that is idle, treat the message as lost and send it again, saying it
  is a resend. A recipient that receives the same message twice acknowledges and acts on it
  once.
