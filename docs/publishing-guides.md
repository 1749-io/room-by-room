# Publish the workflow guides

The repository's GitHub Pages site serves the user guides from the root of the `gh-pages` branch. The Cloudflare site serves the Orchard Fold case study and the Alder Cottage downloads. The documentation build reuses those public assets from GitHub Pages and keeps their relative URLs working.

Edit the six guide fragments and stylesheet in `examples/furnished-room/site/guides/`. The index, navigation, metadata and sitemap come from `tools/build_workflow_docs.py`. Use a checkout of the current `gh-pages` tree for the output, or extract an archive of that branch into an empty preview directory. From the source checkout, run:

```sh
python tools/build_workflow_docs.py /path/to/pages-preview
python -m http.server 8000 --directory /path/to/pages-preview
```

Open the homepage, follow a guide through to its worked example and extract a sample pack. Check the survey link, video, download links and sitemap. Review the generated changes in a pull request against `gh-pages`. Its merge publishes the site using the existing branch-based Pages configuration. Link the source change to the publication pull request.
