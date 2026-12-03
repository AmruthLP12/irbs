from .models import BrandSettings


def brand(request):
    return {"brand": BrandSettings.load()}
