# Dynamic Robot Execution Inputs

## Goal

Accept and validate submitted values for a robot's configured dynamic form at
the execution-start API, persist normalized inputs, and preserve the existing
asynchronous queue, permissions, file storage, and CAPTCHA lifecycle.

## Request contract

`POST /api/robots/execution/start/` accepts JSON in this shape:

```json
{
  "rid": "3",
  "forms": [
    {"name": "username", "type": "text", "value": "test-user"},
    {"name": "year", "type": "number", "value": 1405}
  ]
}
```

`forms` may be omitted or empty for robots without required fields. Each
non-file item contains exactly `name`, `type`, and `value`. A file item contains
`name` and `type: "file"`; its bytes are submitted separately as a multipart
part named after the form field. In multipart requests, `forms` is the JSON
string representation of the array.

The `inputs` map is not part of this contract. The active frontend currently
sends that older shape and will need a separate update before it can call the
new contract; this implementation is backend-only.

## Validation and errors

A dedicated DRF execution-start serializer resolves `rid` and validates
`forms`. It looks up each name in the selected robot's database-backed
`form_schema`; client-provided definitions are never trusted.

The submitted `type` is required and must match the configured type. The
configured type and constraints are authoritative for validation:

- `text`: require a string and enforce `max_length`.
- `number`: require a finite JSON number (not a boolean) and enforce configured
  minimum/maximum bounds.
- `file`: validate the upload against configured extension, size, and
  detectable content constraints.

Reject malformed arrays/items, repeated field names, unknown field names,
unexpected item keys, mismatched types, unknown or duplicate uploads, and
invalid values with field-specific 400 errors. Reject missing required values
or files with field-specific errors. Omitted optional fields are not written
to execution inputs. Missing `rid` is a 400; a nonexistent robot is a 404.

## Persistence and execution flow

After validation and authorization, create a `queued` `RobotExecution` owned by
the authenticated user. Store text and normalized numeric values in
`RobotExecution.inputs` keyed by configured field name. Store files using the
existing private per-execution workspace and `ExecutionFile` records; JSON
contains only safe file-reference metadata (server-generated stored name,
original name, and size), never file objects or absolute paths.

Keep the current `RobotPermission.can_execute` check and duplicate queued/running
conflict behavior. Return HTTP 202 with the existing execution serializer,
including the execution ID and `queued` status. The API does not run Selenium:
the existing queue processor claims the record and `RobotRunner` dispatches
`execution.inputs` to the allowlisted robot function. Preserve current
CAPTCHA/multi-step behavior.

No model migration is expected: the current `Form` schema already includes
required, text-length, numeric-bound, and file constraints.

## Tests

Add focused backend tests for valid text/numeric submissions, normalized
persistence, the queued response, and propagation to the robot-function
boundary. Cover missing/nonexistent `rid`, malformed and duplicate form items,
unknown fields, type mismatches, invalid numeric values, required values,
permission denial, conflict behavior, and multipart file success/failure.
Mock Selenium and external services; do not require a real browser or website.

## Versioning and commits

The backend has no existing release-version source. Add a repository-root
`VERSION` file containing `0.1.0` as the initial feature release, using
`MAJOR.MINOR.PATCH`. There is no backend README to update. Commit every changed
file separately with an explicit path and a concise `feat:` or `fix:` subject.
Do not push.
