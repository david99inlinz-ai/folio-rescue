# Folio Rescue

Work with a local PDF when a browser editor cannot open it. Inspect its page geometry, make a PNG preview, or extract and rotate a set of pages. The Python commands read the file on your machine. They do not need JavaScript, an account, or a running server.

## Run

Use Python 3.11 in a virtual environment. Installing the dependencies requires access to their packages. After installation all three commands work offline.

```sh
python -m pip install -r requirements.txt
python folio_rescue.py inspect input.pdf
python folio_rescue.py preview input.pdf --page 2 --max-size 1200 --output page.png
python folio_rescue.py extract input.pdf --pages 3,1-2 --rotate 90 --output reordered.pdf
python -B -m unittest -v test_folio_rescue
```

- `inspect` writes JSON with the title, page count and per-page MediaBox dimensions in points before rotation. The dimensions account for UserUnit.
- `preview` renders one page. Its longest edge is limited to the requested size, from 16 to 2048 pixels.
- `extract` uses one-based page numbers, inclusive ascending ranges and the order you specify. Repeated selections are allowed. Optional clockwise rotation adds 0, 90, 180 or 270 degrees to each selected page.

Use a new output path in an existing directory. The commands refuse encrypted files and existing outputs. Exit codes are 0 for success, 1 for a document or output failure and 2 for incorrect command syntax. Keep the original. Page extraction does not preserve document-level features such as signatures, bookmarks, forms or the original metadata as a complete set. This utility does not repair damaged PDFs.

## Why the companion patch exists

[Everything issue 299](https://github.com/HeyPuter/everything/issues/299) reports an error mentioning `getOrInsertComputed` after loading a PDF. At [the pinned editor revision](https://github.com/HeyPuter/everything/blob/29453aee8ca22aa6128d7eb7a5e91353de000631/src/pdf/src/editor.js#L2965-L2997), the editor asks for metadata and layer configuration while opening a document. Its [locked PDF.js dependency](https://github.com/HeyPuter/everything/blob/29453aee8ca22aa6128d7eb7a5e91353de000631/src/pdf/package-lock.json) uses the new Map method for those requests in the modern bundle. A synchronous exception during the metadata call occurs before the Promise chain can catch it.

The [two-line patch](patches/compatible-pdf-load.patch) switches both the public API and worker imports to PDF.js's legacy distribution. Its Map compatibility method is present in both entry points. The custom outline transport and worker URL stay intact. The Python tool works independently of this patch.

## Reproduce the compatibility check

Use Node.js 24 and a disposable checkout of `HeyPuter/everything` at `29453aee8ca22aa6128d7eb7a5e91353de000631`. Place a clean copy of the unpacked `pdfjs-dist@6.3.289` package in `../pdfjs-dist` with its build and legacy directories at that location. Verify the package against the editor lockfile before using it. From this project directory run each command separately.

```sh
node replay.mjs ../everything/src/pdf ../pdfjs-dist
git -C ../everything apply --check ../folio-rescue/patches/compatible-pdf-load.patch
git -C ../everything apply ../folio-rescue/patches/compatible-pdf-load.patch
node replay.mjs ../everything/src/pdf ../pdfjs-dist
git -C ../everything apply -R ../folio-rescue/patches/compatible-pdf-load.patch
```

The first replay should exit 1 with a Map method error. After patching it should exit 0 and verify the title, layer configuration and reuse of cached requests. Reversing the patch brings back the failure. Unknown or mixed entry points produce exit 2.

The replay checks SHA-256 values before evaluating reviewed lines from the selected bundles. It uses a separate JavaScript context without the Map method, synthetic worker replies and a small adapter for the legacy helper. It does not import the editor, bundle the app or render a PDF with PDF.js. It confirms a matching failure mechanism. The reporter's browser, build and exact stack are unknown. Real browser uploads, native and fallback workers, production bundling and other browser compatibility requirements remain unverified.

The offline tool was tested independently on generated PDFs. The tests cover ordering, duplicate pages, rotations, a nonblank preview, encrypted input, invalid selections, CLI usage and output protection.

[AGPL-3.0-only](LICENSE) · [Sources and changes](NOTICE)
