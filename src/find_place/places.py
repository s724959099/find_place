"""Google Places API (New) Text Search: turn "name + address" into an official place record."""

import logging
from dataclasses import dataclass

import httpx

from find_place.errors import UpstreamError

log = logging.getLogger(__name__)

ENDPOINT = "https://places.googleapis.com/v1/places:searchText"
# Only the fields we return; the field mask also decides which billing tier Google charges.
FIELD_MASK = ",".join(
    [
        "places.id",
        "places.displayName",
        "places.formattedAddress",
        "places.location",
        "places.googleMapsUri",
    ]
)


@dataclass
class Place:
    place_id: str
    name: str
    formatted_address: str
    latitude: float
    longitude: float
    maps_url: str


class GooglePlacesClient:
    def __init__(self, api_key: str, http: httpx.Client | None = None) -> None:
        self._api_key = api_key
        self._http = http or httpx.Client(timeout=httpx.Timeout(20.0, connect=10.0))

    def close(self) -> None:
        self._http.close()

    def search(self, query: str) -> Place | None:
        try:
            response = self._http.post(
                ENDPOINT,
                json={
                    "textQuery": query,
                    "languageCode": "zh-TW",
                    "regionCode": "TW",
                    "pageSize": 1,
                },
                # The key goes in a header, never the URL, so it cannot end up in access logs.
                headers={"X-Goog-Api-Key": self._api_key, "X-Goog-FieldMask": FIELD_MASK},
            )
        except httpx.HTTPError as error:
            raise UpstreamError("google_places") from error
        if response.status_code != 200:
            log.warning("google places returned HTTP %s", response.status_code)
            raise UpstreamError("google_places", response.status_code)
        results = response.json().get("places") or []
        if not results:
            return None
        top = results[0]
        location = top.get("location") or {}
        return Place(
            place_id=top.get("id", ""),
            name=(top.get("displayName") or {}).get("text", ""),
            formatted_address=top.get("formattedAddress", ""),
            latitude=location.get("latitude", 0.0),
            longitude=location.get("longitude", 0.0),
            maps_url=top.get("googleMapsUri", ""),
        )
