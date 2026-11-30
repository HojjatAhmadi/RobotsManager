"""
Server-side input validation for dynamic robot input schemas.

This module validates execution inputs against a robot's ``form_schema``.
Frontend-supplied input definitions are never trusted: the schema is always
loaded from the database and every value is re-validated server-side.

Files are never stored inside ``RobotExecution.inputs`` JSONField.  Validated
file inputs are represented as a reference dict; the actual bytes are written
to the execution's private ``files/`` directory by the caller (within a
transaction) so filesystem writes can be compensated on database failure.
"""

import math
import os
import re
import uuid
from decimal import Decimal, InvalidOperation

from django.core.exceptions import ValidationError
from django.utils.text import get_valid_filename

from .models import ExecutionFile

SUPPORTED_TYPES = ("text", "number", "file")

# Magic-byte signatures for best-effort file content validation.
# Maps lowercased extension -> list of acceptable header byte prefixes.
FILE_MAGIC_BYTES = {
    "xlsx": [b"\x50\x4b\x03\x04"],  # ZIP-based (Office Open XML)
    "pdf": [b"\x25\x50\x44\x46"],  # %PDF
    "jpg": [b"\xff\xd8\xff"],
    "jpeg": [b"\xff\xd8\xff"],
    "png": [b"\x89\x50\x4e\x47"],
    "zip": [b"\x50\x4b\x03\x04"],
    "txt": [],  # plain text has no reliable magic bytes
    "csv": [],  # no reliable magic bytes
}


class InputValidationError(ValidationError):
    """Raised when input validation fails with a field-keyed error dict."""


def _form_error(form_name, message):
    return {"forms": f"Input '{form_name}': {message}"}


def _safe_stored_filename(original_filename: str) -> str:
    """Generate a server-controlled, safe filename for an uploaded file.

    The original filename is used only to derive the extension.  The stored
    name is a UUID plus a sanitized extension, so it can never collide and can
    never contain path separators.
    """
    base = get_valid_filename(original_filename or "file")
    if "." in base:
        ext = base.rsplit(".", 1)[-1]
    else:
        ext = ""
    ext = re.sub(r"[^A-Za-z0-9]", "", ext)
    stored = uuid.uuid4().hex
    if ext:
        stored = f"{stored}.{ext}"
    return stored


def _validate_file_content(upload, allowed_extensions):
    """Best-effort validation of actual file content via magic bytes.

    Returns ``None`` when acceptable, or an error string on detectable
    mismatch.  Empty extension list means no magic check is enforced.
    """
    if not allowed_extensions:
        return None

    header = upload.read(16)
    upload.seek(0)

    for ext in allowed_extensions:
        signatures = FILE_MAGIC_BYTES.get(ext, [])
        if not signatures:
            return None
        if any(header.startswith(sig) for sig in signatures):
            return None

    return (
        f"File content does not match any allowed extension "
        f"({', '.join(allowed_extensions)})."
    )


def validate_form_values(robot, submitted_forms, uploaded_files):
    """Validate submitted form items and files against a robot's schema.

    This performs pure validation (no filesystem writes).  It returns:

    * ``validated_inputs``: a dict safe to persist in
      ``RobotExecution.inputs``.  Text/number values are primitives; file
      values are reference dicts
      ``{"stored_name": ..., "original_name": ..., "size": ...}``.
    * ``file_write_instructions``: a list of dicts with keys
      ``form_name``, ``upload``, ``stored_name`` describing files the caller
      must write to the execution's private directory.

    Raises ``InputValidationError`` with a field-specific error on any
    validation failure. No files are written here.
    """
    schema = list(robot.form_schema.all())
    schema_by_name = {form.name: form for form in schema}
    submitted_by_name = {}

    for item in submitted_forms:
        name = item["name"]
        if name in submitted_by_name:
            raise InputValidationError(
                _form_error(name, "the form field was submitted more than once.")
            )
        if name not in schema_by_name:
            raise InputValidationError(_form_error(name, "unknown form field."))
        submitted_by_name[name] = item

    unknown_uploads = set(uploaded_files) - set(schema_by_name)
    if unknown_uploads:
        name = sorted(unknown_uploads)[0]
        raise InputValidationError(_form_error(name, "unexpected file upload."))

    validated = {}
    file_write_instructions = []

    for form in schema:
        item = submitted_by_name.get(form.name)
        if hasattr(uploaded_files, "getlist"):
            field_uploads = uploaded_files.getlist(form.name)
        else:
            upload = uploaded_files.get(form.name)
            field_uploads = upload if isinstance(upload, list) else (
                [upload] if upload is not None else []
            )
        if len(field_uploads) > 1:
            raise InputValidationError(
                _form_error(form.name, "multiple files were submitted.")
            )
        upload = field_uploads[0] if field_uploads else None

        if item is not None and item["type"] != form.type:
            raise InputValidationError(
                _form_error(
                    form.name,
                    f"type must be '{form.type}', not '{item['type']}'.",
                )
            )

        if form.type == "file":
            if upload is not None and item is None:
                raise InputValidationError(
                    _form_error(form.name, "file upload requires a matching forms item.")
                )
            if item is not None and "value" in item:
                raise InputValidationError(
                    _form_error(form.name, "file data must be uploaded as a file.")
                )
            if upload is None:
                if form.required:
                    raise InputValidationError(
                        _form_error(form.name, "a file is required.")
                    )
                continue
            file_ref = _validate_file_metadata(form, upload)
            validated[form.name] = file_ref
            file_write_instructions.append(
                {
                    "form_name": form.name,
                    "upload": upload,
                    "stored_name": file_ref["stored_name"],
                }
            )
            continue

        if upload is not None:
            raise InputValidationError(
                _form_error(form.name, "a file upload is not valid for this field.")
            )

        if item is None or item.get("value") is None:
            if form.required:
                raise InputValidationError(
                    _form_error(form.name, "a value is required.")
                )
            continue

        value = item["value"]
        if form.type == "text":
            validated[form.name] = _validate_text(form, value)
        elif form.type == "number":
            validated[form.name] = _validate_number(form, value)
        else:
            raise InputValidationError(
                _form_error(form.name, f"unsupported configured type '{form.type}'.")
            )

    return validated, file_write_instructions


def _validate_text(form, value):
    if value is None:
        return None
    if not isinstance(value, str):
        raise InputValidationError(
            _form_error(form.name, "must be a text string.")
        )
    if form.max_length is not None and len(value) > form.max_length:
        raise InputValidationError(
            _form_error(
                form.name,
                f"exceeds maximum length of {form.max_length} characters.",
            )
        )
    return value


def _validate_number(form, value):
    if value is None:
        return None
    if isinstance(value, bool):
        raise InputValidationError(
            _form_error(form.name, "must be a number, not a boolean.")
        )
    if not isinstance(value, (int, float)):
        raise InputValidationError(
            _form_error(form.name, "must be a number.")
        )
    try:
        num = Decimal(str(value))
    except InvalidOperation as exc:
        raise InputValidationError(
            _form_error(form.name, "must be a valid number.")
        ) from exc
    if not num.is_finite():
        raise InputValidationError(
            _form_error(form.name, "must be a finite number.")
        )
    if form.min_value is not None and num < form.min_value:
        raise InputValidationError(
            _form_error(form.name, f"must be at least {form.min_value}.")
        )
    if form.max_value is not None and num > form.max_value:
        raise InputValidationError(
            _form_error(form.name, f"must be at most {form.max_value}.")
        )
    normalized = float(num)
    if not math.isfinite(normalized):
        raise InputValidationError(
            _form_error(form.name, "must be a finite number.")
        )
    return normalized


def _validate_file_metadata(form, upload):
    """Validate a single uploaded file's metadata without writing to disk.

    Returns a file reference dict or ``None`` when no file was uploaded for a
    non-required field.
    """
    if upload is None:
        return None

    allowed_extensions = form.get_allowed_extensions()
    upload_name = upload.name or ""

    if "." in upload_name:
        ext = upload_name.rsplit(".", 1)[-1].lower()
    else:
        ext = ""
    if allowed_extensions and ext not in allowed_extensions:
        raise InputValidationError(
            _form_error(
                form.name,
                f"file has disallowed extension '.{ext}'. "
                f"Allowed: {', '.join(allowed_extensions) or 'none'}.",
            )
        )

    if form.max_file_size is not None and upload.size > form.max_file_size:
        raise InputValidationError(
            _form_error(
                form.name,
                f"file exceeds maximum size of {form.max_file_size} bytes "
                f"(uploaded {upload.size} bytes).",
            )
        )

    content_error = _validate_file_content(upload, allowed_extensions)
    if content_error:
        raise InputValidationError(
            _form_error(form.name, content_error)
        )

    return {
        "stored_name": _safe_stored_filename(upload_name),
        "original_name": upload_name,
        "size": upload.size,
    }


def write_executed_files(execution, file_write_instructions):
    """Write validated uploaded files to the execution's private directory.

    This is a filesystem operation and must be called within the same
    transaction/unit of work as the RobotExecution creation so that failures
    can be compensated (the caller removes already-written files on error).

    Returns a list of ExecutionFile-ready dicts.
    """
    file_records = []
    files_dir = execution.files_dir
    os.makedirs(files_dir, exist_ok=True)

    for instruction in file_write_instructions:
        upload = instruction["upload"]
        stored_name = instruction["stored_name"]
        stored_path = execution.file_path(stored_name)

        try:
            with open(stored_path, "wb") as dest:
                for chunk in upload.chunks():
                    dest.write(chunk)
        except OSError as exc:
            # Clean up any files already written in this call.
            for record in file_records:
                try:
                    if os.path.exists(record["stored_path"]):
                        os.remove(record["stored_path"])
                except OSError:
                    pass
            raise InputValidationError(
                _form_error(
                    instruction["form_name"],
                    f"failed to store file: {exc}",
                )
            )

        file_records.append(
            {
                "form_name": instruction["form_name"],
                "original_filename": upload.name or "",
                "stored_filename": stored_name,
                "file_size": upload.size,
                "content_type": upload.content_type or "",
                "stored_path": stored_path,
            }
        )

    return file_records


def persist_file_records(execution, file_records):
    """Create ExecutionFile records for validated files linked to an execution."""
    records = []
    for record in file_records:
        records.append(
            ExecutionFile(
                execution=execution,
                form_name=record["form_name"],
                original_filename=record["original_filename"],
                stored_filename=record["stored_filename"],
                file_size=record["file_size"],
                content_type=record["content_type"],
            )
        )
    if records:
        ExecutionFile.objects.bulk_create(records)
    return records
