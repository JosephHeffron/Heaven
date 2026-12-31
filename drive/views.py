import re

from django.conf import settings
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.http import FileResponse, Http404, HttpResponse, JsonResponse, UnreadablePostError
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST, require_safe

from core.access import MEMBER, access
from core.forms import confirm_page, form_page
from core.paging import page_of
from drive import actions, previews, storage
from drive.forms import NameForm, ShareForm
from drive.models import Folder, Item, Upload, place_url
from drive.names import key

AREAS = {"family": "Family Drive", "mine": "My Files"}
SORTS = {"name": "key", "by": "by__name", "date": "made_at", "size": "size"}
LABELS = {"name": "Name", "by": "Added by", "date": "Date added", "size": "Size"}


# Finding things. Each of these gives a 404 for what this person may not see.


def _owner(request, area):
    if area not in AREAS:
        raise Http404
    return request.user if area == "mine" else None


def _folder(request, area, pk):
    owner = _owner(request, area)
    if pk is None:
        return owner, None
    return owner, get_object_or_404(Folder.objects.of(owner), pk=pk)


def _item(request, pk):
    return get_object_or_404(Item.objects.there().seen_by(request.user), pk=pk)


def _my_item(request, pk):
    """To change it. Somebody else's shared file is seen, so that is a plain "no"."""
    item = _item(request, pk)
    if not item.may_change(request.user):
        raise PermissionDenied
    return item


def _paths(owner):
    """The whole path of every folder in one place, with one question to the database."""
    rows = {f.pk: f for f in Folder.objects.of(owner)}

    def path(folder):
        above = rows.get(folder.parent_id)
        return [*(path(above) if above else []), folder]

    return {pk: path(folder) for pk, folder in rows.items()}


def _back(request, default):
    """The list somebody came from, with its sorting and page. Only ever one of our own lists."""
    given = request.POST.get("next") or request.GET.get("next") or ""
    here = url_has_allowed_host_and_scheme(given, {request.get_host()}, request.is_secure())
    return given if here and given.startswith(("/family/", "/mine/")) else default


def _words(folders):
    return " / ".join(folder.name for folder in folders)


# Looking


@access(MEMBER)
@never_cache
@require_safe
def home(request):
    return browse(request, "family")


@access(MEMBER)
@never_cache
@require_safe
def browse(request, area, pk=None):
    owner, folder = _folder(request, area, pk)
    search = request.GET.get("q", "").strip()[:100]
    folders, items = Folder.objects.of(owner), Item.objects.there().of(owner)
    if search:
        folders, items = (
            folders.filter(key__contains=key(search)),
            items.filter(key__contains=key(search)),
        )
    else:
        folders, items = folders.filter(parent=folder), items.filter(folder=folder)
    sort = request.GET.get("sort", "")
    down, by = sort.startswith("-"), sort.removeprefix("-")
    by = by if by in SORTS else "name"
    order = [f"{'-' if down else ''}{SORTS[by]}", "key", "pk"]
    page = page_of(request, items.select_related("by").order_by(*order), 100)
    paths = _paths(owner)
    rows = list(page)
    for item in rows:
        item.mine = item.may_change(request.user)
        item.where = _words(paths[item.folder_id]) if item.folder_id else AREAS[area]
    # A folder has no size of its own, so then they stay in order of their names.
    folder_order = [f"{'-' if down else ''}{SORTS[by]}", "key"] if by != "size" else ["key"]
    on_top = folders.select_related("by").order_by(*folder_order)[:500]
    folders = list(on_top) if page.number == 1 else []
    for one in folders:
        one.can_rename, one.can_remove = one.may_rename(request.user), one.may_remove(request.user)
        one.where = _words(paths[one.pk][:-1]) or AREAS[area]
    columns = [
        {
            "label": label,
            "sort": f"-{name}" if name == by and not down else name,
            "now": ("descending" if down else "ascending") if name == by else "none",
        }
        for name, label in LABELS.items()
    ]
    path = paths[folder.pk] if folder else []
    context = {
        "area": area,
        "area_name": AREAS[area],
        "folder": folder,
        "path": path,
        "where": " / ".join([AREAS[area], *(f.name for f in path)]),
        "folders": folders,
        "undo": _just_trashed(request),
        "above": place_url(owner and owner.pk, folder.parent) if folder else None,
        "sorted_by": LABELS[by],
        "down": down,
        "items": rows,
        "page": page,
        "columns": columns,
        "search": search,
        "sort": sort,
        "here": place_url(owner and owner.pk, folder),
        "chunk": settings.CHUNK_BYTES,
    }
    return render(request, "drive/browse.html", context)


def _just_trashed(request):
    """For the Undo button, on the first page after moving something to Trash."""
    pk = request.session.pop("undo", None)
    trashed = Item.objects.exclude(trashed_at=None).changeable_by(request.user)
    return trashed.filter(pk=pk).first() if pk else None


@access(MEMBER)
@never_cache
@require_safe
def trash(request):
    items = Item.objects.exclude(trashed_at=None).changeable_by(request.user)
    page = page_of(
        request, items.select_related("by", "trashed_by", "folder").order_by("-trashed_at")
    )
    return render(request, "drive/trash.html", {"page": page, "trash_days": settings.TRASH_DAYS})


# Sending files back


@access(MEMBER)
@require_safe
def download(request, pk):
    item = _item(request, pk)
    try:
        file = storage.file_path(item.pk).open("rb")
    except FileNotFoundError:
        raise Http404 from None
    # Always saved, never opened as a page of ours, whatever is in it.
    answer = FileResponse(
        file, as_attachment=True, filename=item.name, content_type="application/octet-stream"
    )
    answer.headers["Cache-Control"] = "private, no-cache"
    answer.headers["Accept-Ranges"] = "bytes"
    answer.headers["ETag"] = f'"{item.pk.hex}"'
    _only_a_part(request, answer, file, item)
    return answer


class _Part:
    """Reads only up to an end, for a download that continues where it broke off."""

    def __init__(self, file, left):
        self.file, self.left = file, left

    def read(self, size):
        data = self.file.read(min(size, self.left))
        self.left -= len(data)
        return data

    def close(self):
        self.file.close()


def _only_a_part(request, answer, file, item):
    match = re.fullmatch(r"bytes=(\d{1,18})-(\d{0,18})", request.headers.get("Range", ""), re.ASCII)
    if not match or request.headers.get("If-Range", answer["ETag"]) != answer["ETag"]:
        return
    start = int(match[1])
    end = min(int(match[2]) if match[2] else item.size - 1, item.size - 1)
    if start >= item.size:
        file.close()
        answer.streaming_content = []
        answer.status_code = 416
        answer.headers["Content-Range"] = f"bytes */{item.size}"
        answer.headers["Content-Length"] = "0"
    elif start <= end:
        file.seek(start)
        part = _Part(file, end - start + 1)
        answer.streaming_content = iter(lambda: part.read(storage.BUFFER), b"")
        answer.status_code = 206
        answer.headers["Content-Range"] = f"bytes {start}-{end}/{item.size}"
        answer.headers["Content-Length"] = str(end - start + 1)


@access(MEMBER)
@require_safe
def preview(request, pk):
    path = previews.path_for(_item(request, pk))
    if path is None:
        raise Http404
    answer = HttpResponse(path.read_bytes(), content_type="image/jpeg")
    answer.headers["Cache-Control"] = "private, max-age=3600"
    return answer


# Changing files


def _named(request, *, form, done, **page):
    """A form whose name may be taken. Then it offers the name that keeps both."""

    def save(form):
        try:
            done(form)
        except actions.Taken as taken:
            form.add_error("name", f"{taken} This name keeps both:")
            form.data = {**form.data.dict(), "name": taken.free}
        except actions.Refused as why:
            form.add_error("name", str(why))

    if form.is_bound and form.is_valid():
        save(form)
        if form.is_valid():
            return redirect(page["then"])
    return form_page(request, form, **page)


@access(MEMBER)
@never_cache
def rename(request, pk):
    item = _my_item(request, pk)
    here = _back(request, place_url(item.owner_id, item.folder))
    return _named(
        request,
        form=NameForm(request.POST or None, initial={"name": item.name}),
        done=lambda form: actions.rename(item, form.cleaned_data["name"]),
        title="Rename file",
        then=here,
        back=here,
    )


@access(MEMBER)
@require_POST
def trash_file(request, pk):
    item = _my_item(request, pk)
    actions.trash(item, request.user)
    request.session["undo"] = str(item.pk)
    return redirect(_back(request, place_url(item.owner_id, item.folder)))


@access(MEMBER)
@require_POST
def restore(request, pk):
    items = Item.objects.exclude(trashed_at=None).changeable_by(request.user)
    item = get_object_or_404(items, pk=pk)
    was = item.name
    actions.restore(item, request.user)
    where = _words(_paths(item.owner)[item.folder_id]) if item.folder_id else ""
    area = AREAS["mine" if item.owner_id else "family"]
    text = f"“{was}” is back in {area}{' / ' if where else ''}{where}."
    if item.name != was:
        text += f" There is another file with that name now, so this one is called “{item.name}”."
    messages.success(request, text)
    return redirect(_back(request, reverse("drive:trash")))


@access(MEMBER)
@never_cache
def share(request, pk):
    """Copies a private file to Family Drive, after saying who will see it."""
    item = get_object_or_404(Item.objects.there().of(request.user), pk=pk)
    paths = _paths(None)
    folders = sorted(
        ((str(pk), f"Family Drive / {_words(path)}") for pk, path in paths.items()),
        key=lambda choice: choice[1].casefold(),
    )

    def done(form):
        chosen = form.cleaned_data["folder"]
        folder = paths[int(chosen)][-1] if chosen else None
        copy = actions.share(item, folder, form.cleaned_data["name"], request.user)
        messages.success(
            request, f"“{copy.name}” is in Family Drive now. Everyone in your family can see it."
        )

    here = _back(request, place_url(item.owner_id, item.folder))
    return _named(
        request,
        form=ShareForm(request.POST or None, initial={"name": item.name}, folders=folders),
        done=done,
        title="Copy to Family Drive?",
        intro="Everyone in your family will be able to see and download this copy. "
        "The one in My Files stays private.",
        button="Yes, share with everyone",
        then=here,
        back=here,
    )


# Folders


@access(MEMBER)
@never_cache
def new_folder(request, area, pk=None):
    owner, parent = _folder(request, area, pk)
    here = _back(request, place_url(owner and owner.pk, parent))
    where = " / ".join([AREAS[area], *([parent.name] if parent else [])])
    who = "Everyone in your family" if owner is None else "Only you"
    return _named(
        request,
        form=NameForm(request.POST or None),
        done=lambda form: actions.new_folder(
            owner, parent, form.cleaned_data["name"], request.user
        ),
        title="New folder",
        intro=f"In {where}. {who} will see it.",
        button="Make folder",
        then=here,
        back=here,
    )


def _my_folder(request, pk, may):
    folder = get_object_or_404(Folder.objects.seen_by(request.user), pk=pk)
    if not may(folder, request.user):
        raise PermissionDenied
    return folder


@access(MEMBER)
@never_cache
def rename_folder(request, pk):
    folder = _my_folder(request, pk, Folder.may_rename)
    here = _back(request, place_url(folder.owner_id, folder.parent))
    return _named(
        request,
        form=NameForm(request.POST or None, initial={"name": folder.name}),
        done=lambda form: actions.rename_folder(folder, form.cleaned_data["name"]),
        title="Rename folder",
        then=here,
        back=here,
    )


@access(MEMBER)
@never_cache
def remove_folder(request, pk):
    folder = _my_folder(request, pk, Folder.may_remove)
    here = _back(request, place_url(folder.owner_id, folder.parent))

    def done():
        try:
            actions.remove_folder(folder, request.user)
        except actions.Refused as why:
            messages.error(request, str(why))
        else:
            messages.success(request, f"The folder “{folder.name}” is removed.")

    return confirm_page(
        request,
        title=f"Remove the folder “{folder.name}”?",
        intro="Only an empty folder can be removed.",
        button="Remove folder",
        done=done,
        then=here,
        back=here,
    )


# Uploads, asked by static/upload.js. Answers are JSON, with `error` in words for the person.


def _answers_json(view):
    def inner(request, *args, **kwargs):
        try:
            return view(request, *args, **kwargs)
        except actions.Refused as why:
            return JsonResponse({"error": str(why), **why.more}, status=why.status)
        except UnreadablePostError:
            return JsonResponse({"error": "The connection broke. Try again."}, status=400)

    return inner


def _number(text):
    return int(text) if re.fullmatch(r"\d{1,18}", text or "", re.ASCII) else None


def _upload(request, pk):
    upload = Upload.objects.filter(pk=pk, by=request.user).select_related("folder", "owner").first()
    if upload is None:
        raise actions.gone()
    return upload


@access(MEMBER)
@require_POST
@_answers_json
def start_upload(request):
    given = request.POST
    pk = _number(given.get("folder"))
    owner, folder = _folder(request, given.get("area"), pk)
    size = _number(given.get("size"))
    if size is None or (given.get("folder") and pk is None):
        raise actions.Refused("That upload does not make sense. Reload the page and try again.")
    keep_both = given.get("keep_both") == "1"
    upload = actions.start(request.user, owner, folder, given.get("name", ""), size, keep_both)
    return JsonResponse({"id": str(upload.pk), "name": upload.name, "received": 0}, status=201)


@access(MEMBER)
@require_http_methods(["GET", "PUT", "DELETE"])
@_answers_json
def upload(request, pk):
    upload = _upload(request, pk)
    if request.method == "DELETE":
        actions.cancel(upload)
        return JsonResponse({})
    received = upload.received
    if request.method == "PUT":
        offset, length = (
            _number(request.GET.get("offset")),
            _number(request.META.get("CONTENT_LENGTH")),
        )
        if offset is None or length is None:
            raise actions.Refused("That piece does not fit. Cancel this upload and start again.")
        received = actions.write(upload, offset, length, request.read)
    return JsonResponse({"received": received})


@access(MEMBER)
@require_POST
@_answers_json
def finish_upload(request, pk):
    # Its answer may have been lost on the way, and then the browser asks again.
    item = Item.objects.filter(pk=pk, by=request.user).first()
    if item is None:
        item = actions.finish(_upload(request, pk), request.POST.get("keep_both") == "1")
    return JsonResponse({"done": True, "name": item.name})
