"""Attachment ownership conversions; reads never rewrite stored templates or files."""
from copy import deepcopy

DESIGN_TYPES = ("rendering", "topology", "strong_current", "weak_current")


def shared_design_documents(payload):
    legacy = payload.get("roomDesignDocuments")
    groups = ([payload.get("templateDesignDocuments") or {}]
              if "templateDesignDocuments" in payload
              else (legacy if isinstance(legacy, dict) else {}).values())
    result = {}
    seen = {key: set() for key in DESIGN_TYPES}
    for group in groups:
        if not isinstance(group, dict):
            continue
        for key in DESIGN_TYPES:
            if not isinstance(group.get(key), list):
                continue
            result.setdefault(key, [])
            for file in group[key]:
                if not isinstance(file, dict) or not isinstance(file.get("url"), str) or not file["url"].strip():
                    continue
                if file["url"] not in seen[key]:
                    seen[key].add(file["url"])
                    result[key].append(deepcopy(file))
    return result


def shared_word_attachments(payload):
    legacy = payload.get("roomWordAttachments")
    groups = ([payload.get("templateWordAttachments") or []]
              if "templateWordAttachments" in payload
              else (legacy if isinstance(legacy, dict) else {}).values())
    result, seen = [], set()
    for files in groups:
        for file in files if isinstance(files, list) else []:
            if isinstance(file, dict) and file.get("id") and file["id"] not in seen:
                seen.add(file["id"])
                result.append(deepcopy(file))
    return result


def template_attachment_fields(payload, *, scope, business_type):
    if scope == "company":
        return {
            "templateDesignDocuments": shared_design_documents(payload),
            "templateWordAttachments": shared_word_attachments(payload),
        }
    # Copying a company template into a personal template/solution gives every
    # room independent references. Personal room maps are never merged.
    names = dict.fromkeys(
        [str(row.get("classroom_type") or "默认教室") for row in payload.get("items") or []]
        + [str(row.get("name")) for row in payload.get("extraClassrooms") or [] if row.get("name")]
        + list((payload.get("roomCounts") or {}).keys())
    ) if business_type == "project" else {"未分组": None}
    return {
        "roomDesignDocuments": (
            {name: deepcopy(shared_design_documents(payload)) for name in names}
            if "templateDesignDocuments" in payload
            else deepcopy(payload["roomDesignDocuments"]) if isinstance(payload.get("roomDesignDocuments"), dict) else {}
        ) if business_type == "project" else {},
        "roomWordAttachments": (
            {name: deepcopy(shared_word_attachments(payload)) for name in names}
            if "templateWordAttachments" in payload
            else deepcopy(payload.get("roomWordAttachments") or {})
        ),
    }


def template_attachment_payload(payload, *, scope, business_type):
    result = deepcopy(payload or {})
    fields = template_attachment_fields(result, scope=scope, business_type=business_type)
    for key in ("roomDesignDocuments", "roomWordAttachments", "templateDesignDocuments", "templateWordAttachments"):
        result.pop(key, None)
    result.update(fields)
    return result


def preserve_template_attachments(payload, previous, *, scope, stored_draft=False):
    """Omitted fields preserve saved/draft references, including explicit empties."""
    result = deepcopy(payload)
    for shared_key, room_key in (("templateDesignDocuments", "roomDesignDocuments"),
                                 ("templateWordAttachments", "roomWordAttachments")):
        if scope == "company":
            if shared_key not in result:
                if stored_draft and room_key in result:
                    # A stored legacy draft owns its references; a newer saved
                    # template must not silently replace that user's draft.
                    continue
                if shared_key in previous:
                    # A stale room-only client must not resurrect removed files.
                    result[shared_key] = deepcopy(previous[shared_key])
                elif room_key not in result:
                    result[room_key] = deepcopy(previous.get(room_key) or {})
        elif room_key not in result:
            result[room_key] = deepcopy(previous.get(room_key) or {})
    return result


def template_word_references(payload, scope):
    return shared_word_attachments(payload or {}) if scope == "company" else (payload or {}).get("roomWordAttachments") or {}
