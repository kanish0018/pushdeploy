"""Preview helpers: the link for one push.

Every build writes a snapshot of its finished files under
previews/<short commit id>/ in the bucket. That folder is both the
preview link for the push and the source a rollback copies back from.
These are pure functions — they make no AWS calls — so they are easy
to test and safe to reuse anywhere.
"""


def preview_path(commit):
    """The snapshot folder for a push: previews/<first 7 chars of the commit>.

    Seven characters is GitHub's short form of a commit id: short
    enough to read, long enough to be unique in practice.
    """
    return f"previews/{commit[:7]}"


def preview_url(site_url, commit):
    """The preview link for a push: the site URL plus its snapshot path.

    An empty commit means there is no snapshot to point at, so there
    is no preview link — the answer is an empty string, not a broken
    link. A trailing slash on the site URL is ignored, so the result
    never has a double slash in the middle.
    """
    if not commit:
        return ""
    return site_url.rstrip("/") + "/" + preview_path(commit)
