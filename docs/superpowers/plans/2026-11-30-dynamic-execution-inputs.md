# Dynamic Robot Execution Inputs Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Accept a validated forms-array request at the robot execution-start endpoint, persist normalized values, and preserve queued execution.

**Architecture:** Parse `forms` as a JSON list for both JSON and multipart requests, then validate each item against the selected robot's stored `form_schema`. A dedicated DRF serializer will produce normalized JSON-safe inputs and file-write instructions; the existing view remains responsible for authorization, duplicate-execution conflict handling, transaction/file persistence, and the 202 queued response.

**Tech Stack:** Python, Django 6.1.1, Django REST Framework 3.18.1, Django `TestCase`/DRF `APIClient`, SQLite test database.

**Spec:** [2026-11-30-dynamic-execution-inputs-design.md](../specs/2026-11-30-dynamic-execution-inputs-design.md)

## Global Constraints

- The canonical request uses `rid` and a `forms` array; multipart uses `forms` as JSON text and file parts named by form field.
- Backend version source is the root `VERSION` file; its required value is `0.1.0`.
- Preserve `RobotPermission.can_execute`, per-user execution ownership, queued status, and HTTP 202 response.
- Use the existing private execution workspace and `ExecutionFile`; never store file objects or absolute paths in JSON.
- Keep CAPTCHA/multi-step execution behavior unchanged.
- No migration or dependency is required.
- Preserve unrelated staged, unstaged, and untracked work; do not modify the frontend; do not push.
- Commit each changed file separately using an explicit path and a concise `feat:` or `fix:` subject.

## Review Focus

- A duplicate `name` in `forms` must fail rather than silently overwrite the first item; test duplicate names in the API test task.
- Numeric strings `"NaN"`/`"Infinity"` and booleans must not pass numeric validation; test those invalid values in the API test task. Raw `NaN`/`Infinity` tokens are invalid JSON and are rejected by DRF's parser before field validation.
- A file item and upload must correspond one-to-one; test a missing required file, duplicate upload parts, file bytes on a non-file field, and unknown upload name in the multipart tests.
- Optional values omitted from the request must remain absent in persisted inputs; test optional file and optional text omission.
- Malformed multipart `forms` JSON and unknown top-level request keys must produce clear 400 errors; test in the serializer/view integration task.

---

### Task 1: Pin the forms-array API behavior

**Files:**
- Modify: `robot_executions/tests.py`

**Interfaces:**
- Consumes: Current endpoint `POST /api/robots/execution/start/` and current `RobotExecution`/`Form` models.
- Produces: API regression tests defining the accepted JSON and multipart forms-array request, normalized persistence, validation errors, permissions, queue behavior, and executor propagation.

- [ ] **Step 1: Update dynamic-input API tests to use `forms`**

Replace the old `inputs` map in `AsyncExecutionTests.test_inputs_are_passed_to_execution` and all request bodies in `DynamicInputSystemTests` with arrays. For example, replace the valid JSON request with:

```python
{
    "rid": self.robot.pk,
    "forms": [
        {"name": "username", "type": "text", "value": "Ali"},
        {"name": "amount", "type": "number", "value": 250000},
    ],
}
```

For multipart requests, replace the `inputs` string with a JSON string containing the matching array, and represent a file with `{"name": "excel_file", "type": "file"}` while keeping the uploaded part keyed by `excel_file`.

- [ ] **Step 2: Add focused invalid-request tests**

Add API tests for missing `rid` (400), nonexistent robot (404), missing required item, unknown form name, duplicate names, mismatched submitted type, non-string text, numeric string, boolean, `"NaN"`/`"Infinity"` strings, out-of-range numbers, malformed item keys, non-list `forms`, malformed multipart `forms` JSON, and unknown top-level keys. Assert the error identifies the relevant field or item and no `RobotExecution` is created. Raw non-finite JSON tokens are not valid JSON and are rejected before this serializer's field validation.

```python
response = client.post(
    self.url_start,
    {
        "rid": self.robot.pk,
        "forms": [
            {"name": "username", "type": "text", "value": "Ali"},
            {"name": "amount", "type": "text", "value": 100},
        ],
    },
    format="json",
)
self.assertEqual(response.status_code, http_status.HTTP_400_BAD_REQUEST)
self.assertIn("amount", str(response.data))
self.assertEqual(RobotExecution.objects.count(), 0)
```

- [ ] **Step 3: Add queue, permission, and normalized-input assertions**

Verify a valid text/number payload returns HTTP 202 with `id` and `status == "queued"`, associates the authenticated user, stores the normalized values in `RobotExecution.inputs`, and does not invoke Selenium in the request. Retain the 403 permission test and 429 duplicate-execution test using the new request shape.

- [ ] **Step 4: Add multipart and runner propagation tests**

Cover valid file metadata/`ExecutionFile` creation, invalid extension and size, missing required file, unexpected file, repeated uploads, rejection of a file part for text/number fields, and rejection of a `value` key on a file item. Add an optional text form to the robot schema and assert it is absent from stored inputs when omitted. Add a mocked queue-to-runner test that adds a configured URL form, submits it, processes the queued execution with mocked Chrome and target function, and asserts the function receives the submitted URL.

```python
response = client.post(
    self.url_start,
    {
        "rid": self.robot.pk,
        "forms": json.dumps([
            {"name": "username", "type": "text", "value": "Ali"},
            {"name": "amount", "type": "number", "value": 100},
            {"name": "excel_file", "type": "file"},
        ]),
        "excel_file": self._make_uploaded_file(
            "excel.xlsx", b"PK\x03\x04" + b"\x00" * 100, "application/vnd.ms-excel"
        ),
    },
    format="multipart",
)
self.assertEqual(response.status_code, http_status.HTTP_202_ACCEPTED)
self.assertEqual(response.data["status"], "queued")
```

- [ ] **Step 5: Run the focused tests and confirm the expected failure**

Run: `.\.venv\Scripts\python.exe manage.py test robot_executions.tests.AsyncExecutionTests robot_executions.tests.DynamicInputSystemTests -v 2`

Expected: new forms-array submissions fail against the current `inputs`-only parser; this is the red phase. Fix test setup/import mistakes, not production code, before proceeding.

- [ ] **Step 6: Commit only the test file**

```powershell
git add -- 'robot_executions\tests.py'
git diff --cached --name-only
git commit -m "feat: test forms-array execution requests" -m "Co-authored-by: Copilot <223556219+Copilot@users.noreply.github.com>"
```

---

### Task 2: Parse and validate forms and uploaded files

**Files:**
- Modify: `robot_executions/validation.py`

**Interfaces:**
- Consumes: `Robot.form_schema`, each `Form` constraint, `request.content_type`, and `request.FILES`.
- Produces: `parse_forms_payload(request) -> tuple[list[dict], dict[str, UploadedFile]]` and `validate_forms(robot, forms, uploaded_files) -> tuple[dict, list[dict]]`. The first return value is JSON-safe normalized inputs; the second is existing file-write instructions.

- [ ] **Step 1: Use the parser tests from Task 1**

Task 1 already asserts JSON `forms` is accepted as a list and multipart `forms` is decoded from JSON text; it also asserts malformed multipart JSON produces 400 with no execution. Keep those tests as the parser contract rather than adding a second parser-specific test.

- [ ] **Step 2: Run the parser-focused test to confirm failure**

Run: `.\.venv\Scripts\python.exe manage.py test robot_executions.tests.DynamicInputSystemTests -v 2`

Expected: the current `parse_inputs_payload` does not recognize `forms`.

- [ ] **Step 3: Implement `parse_forms_payload`**

Accept JSON object input with only `rid` and `forms`; require `forms` to be a list when present. For multipart, parse the `forms` string as a JSON list, retain files by schema field key, and detect repeated file parts with `request.FILES.getlist`. Reject malformed JSON, non-list values, non-object request bodies, and unexpected top-level keys with DRF `ValidationError` details.

Use the interface `parse_forms_payload(request) -> tuple[list[dict], dict[str, UploadedFile]]`. Exclude keys that correspond to `request.FILES` from the top-level data-key check, then validate those uploads against the robot schema in the next step.

- [ ] **Step 4: Implement schema-based normalization**

Build a lookup from `robot.form_schema`. Validate each list item has exactly the allowed keys for its type, require a string name and type, reject duplicate/unknown names, and compare the submitted type to the configured type. Validate text strings and `max_length`; validate numeric primitives, reject booleans and non-finite numbers, and enforce `min_value`/`max_value`. For file items, require no JSON `value`, require at most one matching upload, enforce required/extension/size/content checks, and reuse safe generated filenames. Reject uploads not matched to a configured file form. Return only present optional values; represent uploaded files by safe metadata and append existing file-write instructions.

Use the interface `validate_forms(robot, forms, uploaded_files) -> tuple[dict, list[dict]]`, where the first value is safe for the JSONField and the second contains only the existing file-write instruction fields.

- [ ] **Step 5: Run focused parser and validator API tests**

Run: `.\.venv\Scripts\python.exe manage.py test robot_executions.tests.DynamicInputSystemTests -v 2`

Expected: parser unit behavior is covered, while endpoint tests remain red until the serializer and view use the new functions.

- [ ] **Step 6: Commit only `validation.py`**

```powershell
git add -- 'robot_executions\validation.py'
git diff --cached --name-only
git commit -m "feat: validate forms-array execution inputs" -m "Co-authored-by: Copilot <223556219+Copilot@users.noreply.github.com>"
```

---

### Task 3: Add the execution-start serializer

**Files:**
- Modify: `robot_executions/serializers.py`

**Interfaces:**
- Consumes: parsed `rid`/`forms`, the resolved robot, uploaded files, and `validate_forms`.
- Produces: `ExecutionStartSerializer` whose validated data contains `robot`, normalized `inputs`, and `file_write_instructions`; malformed or schema-invalid values raise field-specific DRF validation errors.

- [ ] **Step 1: Add serializer-level tests through API requests**

Use the tests from Task 1 to pin valid item shapes, required `type`, exact item keys, mismatch behavior, and per-field validation errors. The serializer remains internal to the endpoint, so assert the public response shape rather than implementation details.

- [ ] **Step 2: Add `ExecutionStartSerializer`**

Use `IntegerField` for `rid` and `JSONField(required=False, default=list)` for `forms`. Keep each item as raw JSON until `validate_forms` checks it, so extra item keys are rejected rather than silently discarded by a nested serializer. The view resolves a missing/malformed robot ID as a clear 404 before schema errors are returned; the serializer confirms its `rid` matches the resolved robot and validates form structure and values.

```python
class ExecutionStartSerializer(serializers.Serializer):
    rid = serializers.IntegerField(min_value=1)
    forms = serializers.JSONField(required=False, default=list)
```

- [ ] **Step 3: Validate against the stored schema and expose normalized values**

In `ExecutionStartSerializer.validate`, first require `forms` to be a list, then call `validate_forms` with the resolved robot and request-context uploads. Return `robot`, `inputs`, and `file_write_instructions`; do not keep client `type` or unvalidated file objects in persisted inputs. Ensure type mismatches are rejected and errors name the form field.

- [ ] **Step 4: Run serializer-related API tests**

Run: `.\.venv\Scripts\python.exe manage.py test robot_executions.tests.DynamicInputSystemTests -v 2`

Expected: the serializer behavior is implemented, but tests requiring execution creation remain red until Task 4 connects it to the view.

- [ ] **Step 5: Commit only `serializers.py`**

```powershell
git add -- 'robot_executions\serializers.py'
git diff --cached --name-only
git commit -m "feat: serialize execution start requests" -m "Co-authored-by: Copilot <223556219+Copilot@users.noreply.github.com>"
```

---

### Task 4: Integrate validated forms with the queued start endpoint

**Files:**
- Modify: `robot_executions/views.py`

**Interfaces:**
- Consumes: `parse_forms_payload`, `ExecutionStartSerializer`, current `_check_execute_permission`, `write_executed_files`, and `persist_file_records`.
- Produces: authenticated 202 queued creation with normalized inputs and existing response fields; 400 validation, 403 permission, 404 missing robot, and 429 conflict responses.

- [ ] **Step 1: Resolve the robot and check permission before input disclosure**

Resolve `rid`, returning 400 when absent and 404 when invalid/nonexistent. Use the existing `RobotPermission.can_execute` check and return 403 before exposing schema-validation errors. Keep the existing per-user queued/running/captcha conflict check and its 429 response.

- [ ] **Step 2: Parse and validate through `ExecutionStartSerializer`**

Call `parse_forms_payload`, pass parsed forms, resolved robot, request files, and request context to `ExecutionStartSerializer`, and return `serializer.errors` as HTTP 400. Remove the old `inputs` parser/validator calls from the start path; do not add a `RobotRunner.run` call to the API.

- [ ] **Step 3: Persist the validated values and file records transactionally**

Create `RobotExecution(user=request.user, robot=robot, inputs=validated_data["inputs"], status="queued")` inside the current transaction. Write file instructions to the private execution workspace, persist `ExecutionFile` records, and retain cleanup on exceptions. Return `RobotsExecutionsSerializer(robot_exec).data` with HTTP 202.

- [ ] **Step 4: Run focused tests and confirm green**

Run: `.\.venv\Scripts\python.exe manage.py test robot_executions.tests.AsyncExecutionTests robot_executions.tests.DynamicInputSystemTests -v 2`

Expected: forms-array validation, persistence, permission, conflict, multipart, no-synchronous-execution, and runner propagation tests pass.

- [ ] **Step 5: Commit only `views.py`**

```powershell
git add -- 'robot_executions\views.py'
git diff --cached --name-only
git commit -m "feat: queue validated forms-array executions" -m "Co-authored-by: Copilot <223556219+Copilot@users.noreply.github.com>"
```

---

### Task 5: Establish backend release version

**Files:**
- Create: `VERSION`

**Interfaces:**
- Consumes: User-approved baseline `0.0.0` and feature MINOR increment.
- Produces: Root version source containing exactly `0.1.0` in `MAJOR.MINOR.PATCH` format.

- [ ] **Step 1: Create `VERSION`**

Write exactly `0.1.0` followed by a newline. Do not edit Swagger `default_version`, Django settings, or frontend package metadata.

- [ ] **Step 2: Verify the version file**

Run: `Get-Content VERSION`

Expected: one line, `0.1.0`.

- [ ] **Step 3: Commit only `VERSION`**

```powershell
git add -- 'VERSION'
git diff --cached --name-only
git commit -m "feat: establish backend version 0.1.0" -m "Co-authored-by: Copilot <223556219+Copilot@users.noreply.github.com>"
```

---

### Task 6: Verify the complete backend change

**Files:**
- No additional files unless a directly related test failure requires a focused correction.

**Interfaces:**
- Consumes: All committed serializer, validation, view, test, and version changes.
- Produces: Recorded test commands/results, API contract example and response shape, and a clean separation between this work and preserved user changes.

- [ ] **Step 1: Run the targeted execution and robot tests**

Run: `.\.venv\Scripts\python.exe manage.py test robot_executions.tests robot.tests -v 2`

Expected: all relevant backend execution, form-schema, permission, file, queue, runner, and robot tests pass.

- [ ] **Step 2: Run Django system checks**

Run: `.\.venv\Scripts\python.exe manage.py check`

Expected: no system-check errors.

- [ ] **Step 3: Verify migration state and worktree**

Run:

```powershell
.\.venv\Scripts\python.exe manage.py makemigrations --check --dry-run
git status --short --branch
git log -8 --oneline
```

Expected: no migration changes; only known unrelated pre-existing modifications/untracked files plus committed feature files are present.

- [ ] **Step 4: Report the API contract and evidence**

Show the JSON sample, the actual 202 serializer response shape, precise test commands and results, whether only APIClient tests ran (no live server/browser), the per-file commit hashes, and the frontend follow-up requirement. Do not claim real robot execution was verified unless it was run; this plan uses mocked browser/external calls.
