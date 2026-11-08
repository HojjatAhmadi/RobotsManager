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

import json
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


def _field_error(message):
    return {"inputs": message}


def parse_inputs_payload(request):
    """Extract raw text/number inputs and uploaded files from a request.

    Supports two content types:

    * ``application/json``: ``inputs`` is a JSON object in the body.
    * ``multipart/form-data``: ``inputs`` is a JSON string form field and
      file fields are supplied as ``request.FILES`` keyed by ``Form.name``.

    Returns a tuple ``(raw_inputs, uploaded_files)`` where ``raw_inputs`` is a
    dict of form name -> primitive value and ``uploaded_files`` is a dict of
    form name -> UploadedFile.
    """
    raw_inputs = {}
    uploaded_files = {}

    content_type = request.content_type or ""
    if "multipart/form-data" in content_type:
        inputs_raw = request.data.get("inputs")
        if inputs_raw is not None:
            if isinstance(inputs_raw, str):
                try:
                    parsed = json.loads(inputs_raw)
                except (json.JSONDecodeError, ValueError) as exc:
                    raise InputValidationError(
                        _field_error(f"inputs is not valid JSON: {exc}")
                    )
            elif isinstance(inputs_raw, dict):
                parsed = inputs_raw
            else:
                raise InputValidationError(
                    _field_error("inputs must be a JSON object.")
                )
            if not isinstance(parsed, dict):
                raise InputValidationError(
                    _field_error("inputs must be a JSON object.")
                )
            raw_inputs = parsed

        for field_name, upload in request.FILES.items():
            uploaded_files[field_name] = upload
    else:
        data = request.data or {}
        raw_inputs = data.get("inputs", {})
        if not isinstance(raw_inputs, dict):
            raise InputValidationError(
                _field_error("inputs must be a JSON object.")
            )

    return raw_inputs, uploaded_files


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


def validate_inputs(robot, raw_inputs, uploaded_files):
    """Validate inputs and files against the robot's form schema.

    This performs pure validation (no filesystem writes).  It returns:

    * ``validated_inputs``: a dict safe to persist in
      ``RobotExecution.inputs``.  Text/number values are primitives; file
      values are reference dicts
      ``{"stored_name": ..., "original_name": ..., "size": ...}``.
    * ``file_write_instructions``: a list of dicts with keys
      ``form_name``, ``upload``, ``stored_name`` describing files the caller
      must write to the execution's private directory.

    Raises ``InputValidationError`` with a field-keyed error dict on any
    validation failure.  No files are written to disk here, so there is
    nothing to clean up on validation failure.
    """
    schema = list(robot.form_schema.all())
    schema_by_name = {form.name: form for form in schema}

    unknown_keys = [key for key in raw_inputs.keys() if key not in schema_by_name]
    unknown_upload_keys = [key for key in uploaded_files.keys() if key not in schema_by_name]
    if unknown_keys or unknown_upload_keys:
        details = []
        if unknown_keys:
            details.append(f"unknown input keys: {', '.join(sorted(unknown_keys))}")
        if unknown_upload_keys:
            details.append(
                f"unexpected uploaded files: {', '.join(sorted(unknown_upload_keys))}"
            )
        raise InputValidationError(_field_error("; ".join(details)))

    validated = {}
    file_write_instructions = []

    for form in schema:
        value = raw_inputs.get(form.name, None)
        upload = uploaded_files.get(form.name, None)

        if form.required and value is None and upload is None:
            raise InputValidationError(
                _field_error(
                    f"Missing required input '{form.name}' ({form.label})."
                )
            )

        if form.type == "text":
            validated[form.name] = _validate_text(form, value)
        elif form.type == "number":
            validated[form.name] = _validate_number(form, value)
        elif form.type == "file":
            file_ref = _validate_file_metadata(form, upload)
            if file_ref is not None:
                validated[form.name] = file_ref
                file_write_instructions.append(
                    {
                        "form_name": form.name,
                        "upload": upload,
                        "stored_name": file_ref["stored_name"],
                    }
                )
        else:
            raise InputValidationError(
                _field_error(
                    f"Unsupported input type '{form.type}' for '{form.name}'."
                )
            )

    return validated, file_write_instructions


def _validate_text(form, value):
    if value is None:
        return None
    if not isinstance(value, str):
        raise InputValidationError(
            {"inputs": f"Input '{form.name}' must be a text string."}
        )
    if form.max_length is not None and len(value) > form.max_length:
        raise InputValidationError(
            {
                "inputs": (
                    f"Input '{form.name}' exceeds maximum length of "
                    f"{form.max_length} characters."
                )
            }
        )
    return value


def _validate_number(form, value):
    if value is None:
        return None
    if isinstance(value, bool):
        raise InputValidationError(
            {"inputs": f"Input '{form.name}' must be a number, not a boolean."}
        )
    if not isinstance(value, (int, float)):
        raise InputValidationError(
            {"inputs": f"Input '{form.name}' must be a number."}
        )
    num = Decimal(str(value))
    if form.min_value is not None and num < form.min_value:
        raise InputValidationError(
            {"inputs": f"Input '{form.name}' must be at least {form.min_value}."}
        )
    if form.max_value is not None and num > form.max_value:
        raise InputValidationError(
            {"inputs": f"Input '{form.name}' must be at most {form.max_value}."}
        )
    return float(num)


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
            {
                "inputs": (
                    f"File '{form.name}' has disallowed extension '.{ext}'. "
                    f"Allowed: {', '.join(allowed_extensions) or 'none'}."
                )
            }
        )

    if form.max_file_size is not None and upload.size > form.max_file_size:
        raise InputValidationError(
            {
                "inputs": (
                    f"File '{form.name}' exceeds maximum size of "
                    f"{form.max_file_size} bytes "
                    f"(uploaded {upload.size} bytes)."
                )
            }
        )

    content_error = _validate_file_content(upload, allowed_extensions)
    if content_error:
        raise InputValidationError(
            {"inputs": f"File '{form.name}': {content_error}"}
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
                {"inputs": f"Failed to store file '{instruction['form_name']}': {exc}"}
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
