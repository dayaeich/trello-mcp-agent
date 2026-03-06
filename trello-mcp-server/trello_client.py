import os
import requests
from requests_oauthlib import OAuth1Session

TRELLO_API_BASE = "https://api.trello.com/1"

class TrelloClient:
    """Thin Trello REST client using OAuth 1.0a access tokens."""

    def __init__(self, consumer_key: str, consumer_secret: str,
                 access_token: str, access_token_secret: str):
        self.consumer_key = consumer_key
        self.consumer_secret = consumer_secret
        self.access_token = access_token
        self.access_token_secret = access_token_secret
        self.session = OAuth1Session(
            client_key=consumer_key,
            client_secret=consumer_secret,
            resource_owner_key=access_token,
            resource_owner_secret=access_token_secret,
        )

    def _get(self, path, params=None):
        url = f"{TRELLO_API_BASE}{path}"
        r = self.session.get(url, params=params or {})
        r.raise_for_status()
        return r.json()

    def _post(self, path, data=None):
        url = f"{TRELLO_API_BASE}{path}"
        r = self.session.post(url, data=data or {})
        r.raise_for_status()
        return r.json()

    def _put(self, path, data=None):
        url = f"{TRELLO_API_BASE}{path}"
        r = self.session.put(url, data=data or {})
        r.raise_for_status()
        return r.json()

    def _delete(self, path):
        url = f"{TRELLO_API_BASE}{path}"
        r = self.session.delete(url)
        r.raise_for_status()
        return {"ok": True}

    # ---------- High-level operations used by MCP tools ----------

    def list_boards(self):
        return self._get("/members/me/boards?fields=name,url")

    def list_lists(self, board_id: str):
        return self._get(f"/boards/{board_id}/lists?fields=name")

    def list_cards(self, list_id: str):
        return self._get(f"/lists/{list_id}/cards?fields=name,desc,url,due,idList")

    def create_card(self, list_id: str, name: str, desc: str | None = None,
                    due: str | None = None, labels: str | None = None):
        data = {"idList": list_id, "name": name}
        if desc: data["desc"] = desc
        if due: data["due"] = due
        if labels: data["idLabels"] = labels  
        return self._post("/cards", data=data)

    def move_card(self, card_id: str, new_list_id: str):
        return self._put(f"/cards/{card_id}", data={"idList": new_list_id})

    def update_card(self, card_id: str, name: str | None = None,
                    desc: str | None = None, due: str | None = None):
        payload = {}
        if name is not None: payload["name"] = name
        if desc is not None: payload["desc"] = desc
        if due is not None: payload["due"] = due
        return self._put(f"/cards/{card_id}", data=payload)

    def delete_card(self, card_id: str):
        return self._delete(f"/cards/{card_id}")

    def add_comment(self, card_id: str, text: str):
        return self._post(f"/cards/{card_id}/actions/comments", data={"text": text})
