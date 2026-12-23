# Pillow ImageMath advisory

## Temporary audit exception

The backend dependency audit temporarily ignores `GHSA-rr9w-vmjp-9cg9` for the
exact `pillow==13.0.0` pin. The GitHub-reviewed advisory says there is no fixed
PyPI version yet. Pillow's upstream fix is merged in
[Pillow PR #10641](https://github.com/python-pillow/Pillow/pull/10641), but a
patched release is not published.

The affected code is Pillow's integer divide and modulo operations in
`PIL.ImageMath` for signed 32-bit images. The backend application does not
import `PIL.ImageMath`, `_imagingmath`, or its evaluation functions. Image
decoding uses `PIL.Image` only. DeepSpace's Python sandbox runs submitted code
in a per-request child process inside a separate container with no public
network, no host mounts, dropped capabilities, and CPU, memory, process, and
timeout limits. A child process failure is returned as a failed execution and
does not terminate the API or sandbox HTTP service.

The exception is deliberately limited to this advisory and version. The unit
regression test checks that application code does not import the vulnerable
module and that a child-process failure does not stop a subsequent sandbox
execution. It also checks the exact Pillow pin and the review date. The owner
must review this exception by **2027-01-09**. Remove the `--ignore-vuln` entry,
exception record, and this note when upgrading to a fixed Pillow release.

This is a temporary reachability and containment decision, not a claim that
Pillow 13.0.0 itself contains the upstream fix.
