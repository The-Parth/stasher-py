# Stasher Python Library (`stasher`)

A zero-knowledge, stateful Python client library for [Stasher](https://github.com/stasher/stasher). 

The `stasher` Python library provides full programmatic access to your stashes without ever sending passwords or unencrypted data to the server. All cryptography (PBKDF2-HMAC-SHA256 key derivation, AES-KW key wrapping, and AES-GCM payload encryption/decryption) is executed locally using the Python `cryptography` library, matching browser WebCrypto byte-for-byte.

---

## Key Features

- **No Hardcoded Base URLs**: Ensures safety by requiring explicit `base_url` parameters or `STASHER_BASE_URL` environment configuration.
- **Stateless One-Liners**: Quick stateless helpers (`fetch_stash`, `fetch_section`, `fetch_links`) for lightweight scripts.
- **In-Memory Querying + Strict ID Mutations**: Find links and sections in memory by label, regex, or folder path, while strictly enforcing unique item IDs (`link_id` / `section_id`) for mutations to prevent ambiguous updates.
- **Forbidden Raw JSON Edits**: Raw JSON mutations are disabled. All interactions take place via strongly-typed objects (`StashObject`, `StashSection`, `StashLink`), with read-only `.to_json()` for inspection.
- **Permission Guarding (`@require_admin`)**: Prevents illegal mutations on read-only stashes.
- **Zero-Conflict Auto-Retry**: Automatically syncs, merges, and retries upon encountering HTTP 409 concurrency conflicts.

---

## Installation

```bash
pip install stasher
```

Or install from source:

```bash
cd stasher-py
pip install .
```

---

## Quickstart

### 1. Stateless Fetching (One-Liners)

```python
from stasher import fetch_stash, fetch_section, fetch_links

# Fetch an entire stash statelessly
stash = fetch_stash("https://my-stasher.com", "mystash123", "my-password")

# Fetch a nested section by folder path
work_sec = fetch_section("https://my-stasher.com", "mystash123", "my-password", path=["Work", "Projects"])

# Fetch all github links using regex
github_links = fetch_links("https://my-stasher.com", "mystash123", "my-password", url_pattern=r"github\.com")
```

### 2. Stateful Client & Stash Object

```python
from stasher import StasherClient, StashObject

# Initialize client with explicit base URL
client = StasherClient(base_url="https://my-stasher.com")

# Get existing stash
stash_obj: StashObject = client.get_stash("mystash123", "my-password")

# Add a section and link
sec = stash_obj.add_section("Development Resources")
stash_obj.add_link("https://python.org", label="Python Docs", section_id=sec.id)

# Save encrypted payload to server
stash_obj.save()
```

### 3. Querying & Strict ID-Based Mutations

```python
# 1. Query links in memory by label or regex
matches = stash_obj.find_links(label="Python Docs")
target_link = matches[0]

# 2. Update strictly using unique item ID
stash_obj.update_link(
    link_id=target_link.id,
    label="Official Python Documentation",
    url="https://docs.python.org/3/"
)

# 3. Save changes
stash_obj.save()
```

---

## Complete API Reference

### Stateless Functions

#### `fetch_stash(base_url: str, stash_id: str, password: str) -> StashObject`
Statelessly fetches and decrypts a remote stash.

#### `fetch_section(base_url: str, stash_id: str, password: str, section_id: Optional[str] = None, path: Optional[List[str]] = None, title: Optional[str] = None) -> StashSection`
Statelessly fetches a specific section by ID, folder title path, or title.

#### `fetch_links(base_url: str, stash_id: str, password: str, query: Optional[str] = None, label: Optional[str] = None, url_pattern: Optional[str] = None) -> List[StashLink]`
Statelessly fetches and filters matching links.

---

### `StasherClient`

#### `__init__(base_url: Optional[str] = None)`
- **Parameters**: `base_url` (`Optional[str]`) — If omitted, reads `STASHER_BASE_URL` env var.
- **Raises**: `ValidationError` if no base_url is found.

#### `get_stash(stash_id: str, password: str) -> StashObject`
#### `create_stash(stash_id: str, name: str, admin_password: str, read_password: Optional[str] = None) -> StashObject`
#### `clone_stash(source_stash_id: str, source_password: str, new_stash_id: str, new_name: str, new_admin_password: str, new_read_password: Optional[str] = None) -> StashObject`

---

### `StashObject`

#### Querying & Inspection
- `all_links` (`List[StashLink]`): Flat list of all links across hierarchy.
- `all_sections` (`List[StashSection]`): Flat list of all sections across hierarchy.
- `to_json(indent: Optional[int] = 2) -> str`: Read-only formatted JSON representation.
- `find_links(label: Optional[str], url_pattern: Optional[str], query: Optional[str]) -> List[StashLink]`
- `find_sections(title: Optional[str], query: Optional[str]) -> List[StashSection]`
- `get_section_by_path(path: List[str]) -> StashSection`
- `get_section(section_id: str) -> StashSection`
- `get_link(link_id: str) -> StashLink`

#### Strict ID-Based Mutations (`@require_admin`)
- `add_link(url: str, label: str = "", preview_text: str = "", section_id: Optional[str] = None) -> StashLink`
- `add_section(title: str, description: str = "", parent_section_id: Optional[str] = None) -> StashSection`
- `update_link(link_id: str, url: Optional[str] = None, label: Optional[str] = None, preview_text: Optional[str] = None) -> StashLink`
- `update_section(section_id: str, title: Optional[str] = None, description: Optional[str] = None) -> StashSection`
- `delete_item(item_id: str) -> bool`
- `move_item(item_id: str, target_section_id: Optional[str] = None, target_index: Optional[int] = None) -> Union[StashLink, StashSection]`
- `reorder_items(item_ids: List[str], section_id: Optional[str] = None) -> List[Union[StashLink, StashSection]]`
- `clear_stash() -> None`
- `clear_section(section_id: str) -> None`
- `save(auto_retry: bool = True) -> str`
- `delete() -> bool`

---

## Machine-Readable AI Specification (`AI_DOCS.md` / `SPEC.json`)

AI models and LLM agents can parse `AI_DOCS.md` and `stasher/SPEC.json` directly to interpret signatures, parameter constraints, and exceptions without hallucinating options.

---

## Running Test Suite

```bash
python -m unittest discover -s tests -p "test_*.py"
```
