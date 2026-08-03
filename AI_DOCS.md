# AI & LLM Agent Integration Specification (`AI_DOCS.md`)

This document provides a machine-parseable and structured guide for AI models (e.g. Antigravity, Claude, GPT-4, Cursor) to interpret, generate code for, and execute tasks against the `stasher` Python library.

---

## 1. System Invariants & Rules

1. **No Base URL Defaults**: `base_url` must always be provided explicitly as a parameter to `StasherClient(base_url)` or stateless functions (`fetch_stash`, `fetch_section`, `fetch_links`). Alternatively, `STASHER_BASE_URL` environment variable must be set.
2. **Forbidden Raw JSON Edits**: Calling raw JSON import functions or attempting to mutate underlying dictionaries directly is unsupported. All queries and edits must go through strongly-typed objects (`StashObject`, `StashSection`, `StashLink`). Only read-only `.to_json()` is permitted for inspecting JSON output.
3. **In-Memory Querying vs. Strict ID Mutations**:
   - Query in-memory links and sections by label, URL pattern (regex), text query, or folder path via `find_links()`, `find_sections()`, or `get_section_by_path()`.
   - Perform updates and deletions strictly via unique item IDs (`link_id` or `section_id`) using `update_link(link_id, ...)`, `update_section(section_id, ...)`, `delete_item(item_id)`, or `move_item(item_id, ...)`.
4. **Permissions (`@require_admin`)**: Any mutation or deletion attempt on a read-only stash session (`role == 'read'`) raises `stasher.exceptions.ReadOnlyError`.
5. **Conflict Auto-Retry**: `stash_obj.save(auto_retry=True)` automatically detects `409 Conflict` HTTP responses, syncs remote state, merges local in-memory modifications, re-encrypts, and retries up to 3 times.

---

## 2. API Signature Manifest

```python
from typing import List, Optional, Dict, Any, Union
from stasher import (
    StasherClient,
    StashObject,
    StashSection,
    StashLink,
    fetch_stash,
    fetch_section,
    fetch_links,
)

# Stateless Helpers
fetch_stash(base_url: str, stash_id: str, password: str) -> StashObject
fetch_section(base_url: str, stash_id: str, password: str, section_id: Optional[str] = None, path: Optional[List[str]] = None, title: Optional[str] = None) -> StashSection
fetch_links(base_url: str, stash_id: str, password: str, query: Optional[str] = None, label: Optional[str] = None, url_pattern: Optional[str] = None) -> List[StashLink]

# StasherClient
client = StasherClient(base_url: Optional[str] = None)
client.get_stash(stash_id: str, password: str) -> StashObject
client.create_stash(stash_id: str, name: str, admin_password: str, read_password: Optional[str] = None) -> StashObject
client.clone_stash(source_stash_id: str, source_password: str, new_stash_id: str, new_name: str, new_admin_password: str, new_read_password: Optional[str] = None) -> StashObject

# StashObject Query & Read-Only Methods
stash_obj.all_links -> List[StashLink]
stash_obj.all_sections -> List[StashSection]
stash_obj.to_json(indent: Optional[int] = 2) -> str
stash_obj.find_links(label: Optional[str] = None, url_pattern: Optional[str] = None, query: Optional[str] = None) -> List[StashLink]
stash_obj.find_sections(title: Optional[str] = None, query: Optional[str] = None) -> List[StashSection]
stash_obj.get_section_by_path(path: List[str]) -> StashSection
stash_obj.get_section(section_id: str) -> StashSection
stash_obj.get_link(link_id: str) -> StashLink

# StashObject Protected Mutation Methods (@require_admin)
stash_obj.add_link(url: str, label: str = "", preview_text: str = "", section_id: Optional[str] = None) -> StashLink
stash_obj.add_section(title: str, description: str = "", parent_section_id: Optional[str] = None) -> StashSection
stash_obj.update_link(link_id: str, url: Optional[str] = None, label: Optional[str] = None, preview_text: Optional[str] = None) -> StashLink
stash_obj.update_section(section_id: str, title: Optional[str] = None, description: Optional[str] = None) -> StashSection
stash_obj.delete_item(item_id: str) -> bool
stash_obj.move_item(item_id: str, target_section_id: Optional[str] = None, target_index: Optional[int] = None) -> Union[StashLink, StashSection]
stash_obj.reorder_items(item_ids: List[str], section_id: Optional[str] = None) -> List[Union[StashLink, StashSection]]
stash_obj.clear_stash() -> None
stash_obj.clear_section(section_id: str) -> None
stash_obj.save(auto_retry: bool = True) -> str
stash_obj.delete() -> bool
```

---

## 3. Exception Hierarchy

- `StasherError` (base exception)
  - `AuthenticationError` (wrong password or invalid bearer token)
  - `StashNotFoundError` (404 stash not found)
  - `StashAlreadyExistsError` (409 stash creation conflict)
  - `ConcurrencyError` (409 version mismatch after retries)
  - `ReadOnlyError` (mutation attempted on read-only session)
  - `ItemNotFoundError` (section or link ID not found)
  - `ValidationError` (missing base_url, invalid depth, or mismatched IDs)
