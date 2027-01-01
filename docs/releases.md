# Versions and release files

The package version, Git tag, and versioned documentation identify the
same release. For example, Sciregress `0.1.0` corresponds to tag
`v0.1.0`. Use the documentation linked from that version's PyPI page or
the files in its source archive. The default branch may describe newer
behavior. [Changelog](../CHANGELOG.md)

For versions already available on PyPI, pin the version used by your project.

```sh
python -m pip install 'sciregress==0.1.0'
python -m sciregress --version
```

For an unpublished version, install the checkout or unpacked source archive
with `python -m pip install .`. The [quickstart](../README.md#install)
shows how to set up a local environment.

GitHub releases provide the wheel, source archive, and a checksum file.
Download all three files into the same directory and verify the downloads.

```sh
sha256sum -c SHA256SUMS
```

GitHub shows the verified signature on the annotated release tag. The
PyPI files are published using Trusted Publishing. PyPI also shows
available provenance attestations on a file's details page.
[GitHub releases](https://github.com/ybchaabane/sciregress/releases)
· [PyPI attestations](https://docs.pypi.org/attestations/)
