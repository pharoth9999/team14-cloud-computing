# Lambda Plan

- **Team:** Team 14
- **Project name:** University Resource Sharing System
- **Team repository URL: https://github.com/pharoth9999/team14-cloud-computing.git**
- **Lab session date: 12/15/2026**
- **Members present: Thy Pharoth & Sam Nangalex & Peng Seyha & Oun Rithi & Rom Tola**
- **Report written by: Thy Pharoth & Sam Nangalex**

---

## 1. Our app and where Lambda fits

University Resource Sharing System is a document-sharing site for students at the Institute of Technology of Cambodia: students upload course documents (PDF, Word, PowerPoint), an admin reviews each one, and approved documents become visible to the students of that department and year. Today the API on EC2 receives every upload in full, holds it in memory and checks its type while the student waits. That check, and the other work that follows an upload, a deletion or a backup, should happen in the background: the browser sends the file straight to S3, and Lambda functions react to what lands there.

## 2. Event inventory

User stories behind the rows:

- **Upload:** "As a student, I want to upload my course notes so that classmates in my department and year can study from them."
- **Review:** "As an admin, I want to know when a new document is waiting so that students do not wait long for it to appear."
- **Profile:** "As a student, I want to add a profile photo so that others recognise who shared a document."
- **Browse:** "As a student, I want to see the first page of a document before I open it."
- **Keep data safe:** "As an admin, I want a working backup every night so that we can recover the site if the server is lost."

| # | When ___ happens (the event) | Event source (service and event type) | Function name | Then ___ (what the function does) | Result goes to | Now / Later |
|---|---|---|---|---|---|---|
| 1 | A student uploads a document (Upload) | S3 `team14-documents-…`, `PUT` in `incoming/` | `team14-check-document` | Checks the type, the size (50 MB at most) and the first bytes, then moves the file to `pending/` or `rejected/` | `pending/` or `rejected/` in the same bucket, one log line | Now |
| 2 | A checked document arrives in `pending/` (Review) | S3 `team14-documents-…`, `Copy` in `pending/` (it arrives by `copy_object`, not by `PUT`) | `team14-notify-reviewers` | Posts "New document to review: name, size" to the admins' Telegram topic | Telegram admin topic, one log line | Now |
| 3 | A student uploads a profile photo (Profile) | S3 `team14-images-…`, `PUT` in `incoming/` | `team14-check-avatar` | Accepts JPEG, PNG or WebP up to 20 MB, checked by its first bytes, and moves it to `avatars/` or `rejected/` | `avatars/` or `rejected/`, one log line | Now |
| 4 | The nightly database backup arrives (Keep data safe) | S3 `team14-backups-…`, `Multipart upload completed` in `daily/`, suffix `.sql.gz` (the AWS CLI uploads a file over 8 MB in parts, so it is not a `PUT`) | `team14-check-backup` | Checks that the dump is larger than 1 KB and logs its size; a failure is easy to spot in the log | One log line; later an email through SNS | Now |
| 5 | An admin approves a document (Browse) | S3 `team14-documents-…`, `Copy` in `approved/` | `team14-make-preview` | Draws the first page as a PNG preview | `previews/` | Later: it needs a PDF library (PyMuPDF) packaged as a Lambda layer |
| 6 | Every night at 03:00 (Keep data safe) | Amazon EventBridge schedule | `team14-purge-expired` | Deletes expired sign-in tokens and old read notifications from the database | PostgreSQL on EC2 | Later: it needs a schedule and a network path into the database |

## 3. The first function we will build

| Item | Our answer |
|---|---|
| Function name | `team14-check-document` |
| User story it serves | "As a student, I want to upload my course notes so that classmates in my department and year can study from them." |
| Trigger | Bucket: `team14-documents-<Account ID>` · Event type: `PUT` and `Multipart upload completed` (a large file uploaded through the S3 console arrives in parts, not as one `PUT`) · Prefix filter: `incoming/` · Suffix filter: none (the function checks the type itself, because a document can be `.pdf`, `.docx`, `.pptx` and more) |
| What it reads from the event | The bucket name and the object key (`event['Records'][0]['s3']`), for example `incoming/<id>/notes.pdf`. The key is decoded with `unquote_plus`. |
| What it does, step by step | 1. Skip the file if it is not under `incoming/`, or if it is already gone (the same event can arrive twice). 2. Read its size with `head_object` and its first 16 bytes with a range `get_object`. 3. Accept it only if the extension is allowed, the size is between 1 byte and 50 MB, and the first bytes match the type (a PDF starts with `%PDF-`, a `.docx` or `.pptx` with `PK`, and so on), the same rules the API uses today. 4. Copy it to `pending/<id>/notes.pdf` if accepted, otherwise to `rejected/<id>/notes.pdf`. 5. Delete it from `incoming/`. 6. Log one line. |
| What it writes, and where | The file under `pending/` or `rejected/` in the same bucket, and one log line |
| Runtime | Python 3.12 |
| Execution role | `LabRole` |
| Memory and timeout | 128 MB, 30 seconds. It reads only 16 bytes; the copy happens inside S3, so the file never passes through the function. Copying a 50 MB file takes a few seconds, so the 3-second default is too short and 30 seconds leaves room. |
| What it writes to CloudWatch Logs | `accepted incoming/<id>/notes.pdf (52310 bytes) -> pending/<id>/notes.pdf`, or `rejected incoming/<id>/notes.pdf (17 bytes): the content is not really .pdf -> rejected/<id>/notes.pdf` |
| What happens if it fails | S3 starts the function asynchronously, so Lambda retries a failed run twice. The file stays in `incoming/` until a run succeeds. If the copy worked but the delete failed, the retry copies the file again to the same key and then deletes it, so a second run gives the same result. |

The code is in `lambda/team14-check-document/lambda_function.py`, with a console test event in `test-event.json` next to it. It uses only `boto3`, so there is nothing to install. The function and the bucket both carry the tag `Project` = `team14`.

### Loop check

- Does it write into the bucket that triggers it? **Yes**
- If yes, what stops its own output from starting it again? The trigger has the prefix filter `incoming/`, and the function writes only under `pending/` and `rejected/`. Its copies are also `Copy` events, which the trigger does not listen for. The function also skips any key that is not under `incoming/`, as a second guard.

## 4. Event flow

![Event flow for the first function](images/01-event-flow.png)

## 5. Test plan

| # | What we do | What we expect to see |
|---|---|---|
| 1 | Upload a real `test.pdf` to `incoming/test-001/` | `pending/test-001/test.pdf` appears, `incoming/` is empty, and the log shows `accepted incoming/test-001/test.pdf (… bytes) -> pending/test-001/test.pdf` |
| 2 | Rename a text file to `notes.pdf` and upload it to `incoming/test-002/` | It lands in `rejected/test-002/notes.pdf`, and the log says `the content is not really .pdf` |
| 3 | Upload `setup.exe` to `incoming/test-003/` | It lands in `rejected/`, and the log says `type .exe is not allowed` |
| 4 | Upload a PDF larger than 50 MB to `incoming/test-004/` through the S3 console | The function runs even though the console uploads it in parts; the file lands in `rejected/`, and the log says `larger than 50 MB` |
| 5 | Upload a PDF straight to `pending/test-005/` | The function does not run: no new log line (the prefix filter) |
| 6 | Run the function twice from the console with `test-event.json`, after test 1 | The second run logs `already handled incoming/test-001/test.pdf` and changes nothing |
| 7 | Upload `my lecture.docx` (a name with a space) | It lands in `pending/` with its name intact: the key was decoded correctly |

## 6. Evidence (if you built a prototype today)

Not built in AWS yet; we only tested the code against a fake S3 on a laptop.

## 7. Who did what

| Member | Part of the work today |
|---|---|
| | |
| | |
| | |
| | |

## 8. Questions

1. **Why is the work of your first function better done by a Lambda function than by the code on your EC2 web server?**
   Our web server is one small EC2 instance with 2 GB of memory, shared with PostgreSQL. Today the API holds each uploaded file in memory while it checks it, so a few large uploads at once can run the server out of memory and slow the site down for everyone. If the browser sends the file straight to S3 and Lambda checks it, the file never passes through the web server, the student does not wait for the check, and we pay nothing while nobody is uploading.

2. **Choose one event from your table that would not suit Lambda, or that you marked Later. Why not, or what is missing?**
   `team14-purge-expired` (row 6) is Later. It starts from a schedule, not from S3, so it needs Amazon EventBridge, which we have not covered yet. It also has to reach PostgreSQL, which runs on our EC2 instance and is deliberately closed to the internet, so the function would need to run inside our VPC with a security group rule that lets it in.

3. **Fifty users upload a file in the same minute. What does Lambda do, and what would your EC2 web server have to do to handle the same work itself?**
   S3 sends fifty events, and Lambda starts as many copies of the function as it needs, side by side, up to the account's concurrency limit. Each run takes a second or two and then stops, and we pay only for those seconds. The EC2 server would have to receive all fifty files itself: at 50 MB each that is up to 2.5 GB in memory, more than the whole server has. It would have to queue the uploads and make students wait, or we would have to pay for a bigger server that sits idle the rest of the day.

---

## Before the leader sends

- [ ] Every name follows the naming rules above.
- [ ] The event inventory has at least four rows from at least two user stories.
- [ ] Section 3 is complete, including the loop check.
- [ ] Every picture shows in the Workspace tab of the course website.
- [ ] The pull request is merged into `main`.
- [ ] The Lab 6 resources are deleted, and any prototype function and bucket are either deleted or named by the rules above.
