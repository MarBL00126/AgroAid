import planetary_computer
from pystac_client import Client

catalog = Client.open(
    "https://planetarycomputer.microsoft.com/api/stac/v1"
)

search = catalog.search(
    collections=["sentinel-2-l2a"],
    bbox=[-59.10, -27.55, -58.80, -27.35],
    datetime="2026-09-01/2026-09-30",
    query={
        "eo:cloud_cover": {
            "lt": 30
        }
    }
)

items = list(search.items())

print(f"Imágenes encontradas: {len(items)}")

for item in items[:10]:
    print(
        "ID:", item.id,
        "| Fecha:", item.datetime,
        "| Nubes:", item.properties.get("eo:cloud_cover")
    )