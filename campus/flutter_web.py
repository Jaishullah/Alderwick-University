from django.conf import settings
from django.http import HttpResponse


def flutter_web(request, asset="index.html"):
    if not settings.DEBUG:
        from django.http import Http404
        raise Http404
    output = settings.BASE_DIR / "frontend" / "build" / "web"
    if not (output / "index.html").is_file():
        return HttpResponse("Build Flutter Web first. See the README.", status=503, content_type="text/plain")
    from django.views.static import serve as serve_file
    from pathlib import PurePosixPath
    if "text/html" in request.headers.get("Accept","") and not PurePosixPath(asset).suffix:
        asset="index.html"
    response = serve_file(request, asset, document_root=output, show_indexes=False)
    response["Cache-Control"] = "no-cache"
    return response
