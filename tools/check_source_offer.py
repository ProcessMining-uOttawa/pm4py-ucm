# SPDX-License-Identifier: GPL-3.0-or-later
"""Check a deployment's offer of its corresponding source before publishing it.

    python tools/check_source_offer.py                 # the state only
    python tools/check_source_offer.py --open          # and the link opens anonymously
    python tools/check_source_offer.py --open --compare
                                                       # and its files are the deployed files

Run it in the checkout that will be deployed (or that is deployed), with
the deployment's environment (``PM4PY_UCM_SOURCE_URL`` if it sets one). Opt-in,
like ``tools/benchmark.py``: it is not part of the test suite, which checks
each state of the offer with throw-away repositories
(``tests/test_source_offer.py``).

**Why.** The web app includes code adapted from PM4Py, under the AGPL, whose
section 13 asks a network service to offer its users the corresponding source
of what they use. The footer's **Source code and licences** link is that
offer (``web/ucm_app/source_offer.py``); this tool checks that it holds:

1. **State.** ``published`` (a remote branch has the commit, and no source
   file differs from it) or ``deployment`` (the deployment supplied its own
   URL) pass; ``local-changes``, ``unpublished`` and ``unknown`` fail: publish
   the deployed code, or deploy the published code, first.
2. ``--open``: the link answers 200 without credentials.
3. ``--compare`` (needs the commit; downloads its archive from GitHub): every
   file under the source paths in the archive matches the checkout, and the
   checkout has no source file the archive lacks. Line endings are
   normalised (a Windows checkout converts them).

The exit status is 0 when every requested check passes, 1 otherwise.
"""
from __future__ import annotations

import argparse
import io
import subprocess  # nosec B404 - fixed git arguments, no shell
import sys
import tarfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "web"))

from ucm_app import source_offer as so  # noqa: E402

ARCHIVE = "https://codeload.github.com/ProcessMining-uOttawa/pm4py-ucm/tar.gz/{sha}"


def _norm(data: bytes) -> bytes:
    return data.replace(b"\r\n", b"\n")


def opens_anonymously(url: str) -> bool:
    request = urllib.request.Request(url, method="GET",
                                     headers={"User-Agent": "source-offer-check"})
    try:
        with urllib.request.urlopen(request, timeout=30) as response:  # nosec B310 - https only
            return response.status == 200
    except OSError as exc:
        print(f"  could not open {url}: {exc}")
        return False


def compare(offer: so.SourceOffer) -> bool:
    if not offer.revision:
        print("  no commit to compare with (a deployment URL or an unknown "
              "revision): compare its files by hand")
        return False
    with urllib.request.urlopen(ARCHIVE.format(sha=offer.revision),  # nosec B310
                                timeout=120) as response:
        archive = tarfile.open(fileobj=io.BytesIO(response.read()), mode="r:gz")
    published = {}
    for member in archive.getmembers():
        if not member.isfile():
            continue
        rel = member.name.split("/", 1)[1]
        if rel.split("/", 1)[0] in so.SOURCE_PATHS:
            extracted = archive.extractfile(member)
            if extracted is not None:
                published[rel] = _norm(extracted.read())
    listed = subprocess.run(  # nosec B603 B607 - fixed arguments
        ["git", "ls-files", "--cached", "--others", "--exclude-standard", "--",
         *so.SOURCE_PATHS], cwd=ROOT, capture_output=True, text=True,
        check=True).stdout.split()
    local = {rel: _norm((ROOT / rel).read_bytes()) for rel in listed
             if (ROOT / rel).is_file()}
    differ = sorted(r for r in set(published) & set(local)
                    if published[r] != local[r])
    only_local = sorted(set(local) - set(published))
    only_published = sorted(set(published) - set(local))
    for title, files in (("differ", differ), ("not published", only_local),
                         ("published but not deployed", only_published)):
        for rel in files[:20]:
            print(f"  {title}: {rel}")
    print(f"  {len(published)} published source files, {len(local)} deployed")
    return not (differ or only_local or only_published)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--open", action="store_true",
                        help="check that the link opens without credentials")
    parser.add_argument("--compare", action="store_true",
                        help="compare the published files with this checkout")
    args = parser.parse_args(argv)

    offer = so.find(ROOT)
    print(f"state: {offer.state}" + (f" ({offer.note})" if offer.note else ""))
    print(f"source: {offer.url}")
    ok = offer.state in ("published", "deployment")
    if args.open:
        opened = opens_anonymously(offer.url)
        print(f"opens anonymously: {opened}")
        ok &= opened
    if args.compare:
        same = compare(offer)
        print(f"published files are the deployed files: {same}")
        ok &= same
    print("source offer verified" if ok else "source offer NOT verified")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
