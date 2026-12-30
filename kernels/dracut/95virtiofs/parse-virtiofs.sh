#!/usr/bin/sh
# shellcheck disable=SC2154,SC2034 # dracut sets root, and reads rootok.

if [ "${root%%:*}" = "virtiofs" ] ; then
   modprobe virtiofs

   rootok=1
fi
