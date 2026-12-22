"""In-memory stand-in for the parts of google-genai the uploader uses."""

from __future__ import annotations

import itertools
from types import SimpleNamespace as NS


class FakeGenAI:
    def __init__(self, fail_filenames: set[str] = frozenset()):
        self._ids = itertools.count(1)
        self.stores: dict[str, NS] = {}
        self.docs: dict[str, NS] = {}           # document name -> document
        self.uploaded_bytes: list[bytes] = []
        self.fail_filenames = set(fail_filenames)

        self.file_search_stores = NS(
            create=self._store_create,
            get=lambda name: self._store_view(name),
            list=lambda: list(self.stores.values()),
            upload_to_file_search_store=self._upload,
            documents=NS(list=self._docs_list, delete=self._docs_delete),
        )
        self.operations = NS(get=self._op_get)

    def _store_create(self, config):
        store = NS(name=f"fileSearchStores/s{next(self._ids)}", display_name=config["display_name"])
        self.stores[store.name] = store
        return store

    def _store_view(self, name):
        states = [d.state for d in self.docs.values()]
        return NS(name=name,
                  active_documents_count=states.count("STATE_ACTIVE"),
                  pending_documents_count=states.count("STATE_PENDING"),
                  failed_documents_count=states.count("STATE_FAILED"))

    def _upload(self, file_search_store_name, file, config):
        self.uploaded_bytes.append(file.read())
        name = f"{file_search_store_name}/documents/d{next(self._ids)}"
        failed = config["display_name"] in self.fail_filenames
        self.docs[name] = NS(
            name=name,
            display_name=config["display_name"],
            state="STATE_PENDING",
            custom_metadata=[NS(key=m["key"], string_value=m["string_value"])
                             for m in config["custom_metadata"]],
            chunking_config=config["chunking_config"],
            _fail=failed,
        )
        return NS(done=False, error=None, response=None, _doc=name)

    def _op_get(self, op):
        doc = self.docs[op._doc]
        doc.state = "STATE_FAILED" if doc._fail else "STATE_ACTIVE"
        return NS(done=True, error={"message": "boom"} if doc._fail else None,
                  response=NS(document_name=doc.name), _doc=op._doc)

    def _docs_list(self, parent, config=None):
        return [d for d in self.docs.values() if d.name.startswith(parent + "/")]

    def _docs_delete(self, name, config=None):
        assert config == {"force": True}
        self.docs.pop(name, None)
