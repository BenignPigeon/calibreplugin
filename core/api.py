#!/usr/bin/env python
# vim:fileencoding=UTF-8:ts=4:sw=4:sta:et:sts=4:ai
from __future__ import (unicode_literals, division, absolute_import, print_function)

__license__ = 'GPL v3'
__copyright__ = '2026, benignpigeon'
__docformat__ = 'restructuredtext en'

import json
import urllib.error
import urllib.request

USER_AGENT = (
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
    '(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36'
)
PAGE_SIZE = 100


class AbsClient(object):
    '''
    HTTP client for the Audiobookshelf API.
    All requests include a browser User-Agent to pass Cloudflare.
    '''

    def __init__(self, server_url):
        self.server_url = (server_url or '').rstrip('/')
        self.token = None
        self.refresh_token = None

    def _headers(self, json_content=False):
        headers = {'User-Agent': USER_AGENT}
        if self.token:
            headers['Authorization'] = f'Bearer {self.token}'
        if json_content:
            headers['Content-Type'] = 'application/json'
        return headers

    def _store_session(self, result):
        user = (result or {}).get('user') or {}
        # v2.26+ JWT. Legacy user.token was removed in v3.0.0.
        token = user.get('accessToken') or user.get('token')
        refresh = user.get('refreshToken')
        if refresh:
            self.refresh_token = refresh
        if not token:
            message = (result or {}).get('error') or 'No token received from server'
            raise Exception(message)
        self.token = token
        return token

    def _open(self, url, data=None, json_content=False, allow_refresh=True):
        req = urllib.request.Request(
            url, data=data, headers=self._headers(json_content=json_content)
        )
        try:
            return urllib.request.urlopen(req)
        except urllib.error.HTTPError as e:
            error_body = e.read().decode('utf-8', errors='ignore')
            if e.code == 401 and allow_refresh and self._refresh():
                return self._open(
                    url, data=data, json_content=json_content, allow_refresh=False
                )
            raise Exception(f'Request failed: {e.code} - {error_body}')

    def _read_json(self, url, data=None, json_content=False, allow_refresh=True):
        with self._open(url, data, json_content, allow_refresh) as response:
            return json.loads(response.read().decode())

    def _get_json(self, url):
        return self._read_json(url)

    def _refresh(self):
        if not self.refresh_token:
            return False
        headers = self._headers(json_content=True)
        headers['x-refresh-token'] = self.refresh_token
        headers['x-return-tokens'] = 'true'
        req = urllib.request.Request(
            f'{self.server_url}/auth/refresh',
            data=b'{}',
            headers=headers,
        )
        try:
            with urllib.request.urlopen(req) as response:
                result = json.loads(response.read().decode())
        except urllib.error.HTTPError:
            return False
        except Exception:
            return False
        try:
            self._store_session(result)
        except Exception:
            return False
        return True

    def login(self, username, password):
        login_data = json.dumps({
            'username': username,
            'password': password
        }).encode('utf-8')
        headers = self._headers(json_content=True)
        headers['x-return-tokens'] = 'true'
        req = urllib.request.Request(
            f'{self.server_url}/login',
            data=login_data,
            headers=headers,
        )
        try:
            with urllib.request.urlopen(req) as response:
                result = json.loads(response.read().decode())
        except urllib.error.HTTPError as e:
            error_body = e.read().decode('utf-8', errors='ignore')
            raise Exception(f'Authentication failed: {e.code} - {error_body}')
        return self._store_session(result)

    def get_libraries(self):
        data = self._get_json(f'{self.server_url}/api/libraries')
        return data.get('libraries', [])

    def get_library_items(self, library_id):
        '''
        Fetch all items in a library, following pagination.
        '''
        items = []
        page = 0
        while True:
            url = (
                f'{self.server_url}/api/libraries/{library_id}/items'
                f'?limit={PAGE_SIZE}&page={page}'
            )
            data = self._get_json(url)
            results = data.get('results', [])
            items.extend(results)

            total = data.get('total')
            if not results:
                break
            if total is not None and len(items) >= total:
                break
            if len(results) < PAGE_SIZE:
                break
            page += 1
        return items

    def get_item(self, item_id):
        return self._get_json(f'{self.server_url}/api/items/{item_id}')

    def download_to_path(self, item_id, ino, dest_path):
        if ino:
            url = f'{self.server_url}/api/items/{item_id}/file/{ino}/download'
        else:
            url = f'{self.server_url}/api/items/{item_id}/download'

        with self._open(url) as response, open(dest_path, 'wb') as out_file:
            while True:
                chunk = response.read(16384)
                if not chunk:
                    break
                out_file.write(chunk)


def normalize_item(item, library_name=None):
    '''
    Flatten an ABS library-item payload for the book picker UI.
    '''
    media = item.get('media') or {}
    metadata = media.get('metadata') or {}
    title = metadata.get('title') or item.get('title') or 'Unknown'
    author = (
        metadata.get('authorName')
        or metadata.get('author')
        or ''
    )
    return {
        'id': item.get('id'),
        'title': title,
        'author': author,
        'library_name': library_name or '',
    }
