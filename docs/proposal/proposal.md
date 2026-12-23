# Proposal and Architecture Design

- **Team:** Team 14
- **App name:** Techno Share (University Resource Sharing System)
- **Team repository URL:** https://github.com/pharoth9999/team14-cloud-computing.git
- **Report written by:** Sam Nangalex, Thy Pharoth,  Peng Seyha, Oun Rithi, Rom Tola
- **Date:** 12/23/2026

## 1. The problem and the users

ITC students need an organized place to find course documents and share learning resources with classmates in the same department and year. Techno Share is a university resource-sharing app for students, department moderators, and administrators. Students can submit course documents for review, browse approved resources for their audience, and offer or request donated books. This replaces files scattered across chats with a searchable library and a clear moderation process.

## 2. Features

### Minimum features (we commit to these)

| # | User story | How we will show it works in the demo |
|---|---|---|
| 1 | As a student, I want to register, verify my email, and set my department and year so the app can show resources intended for me. | Register, verify the account, choose a department and year, and sign in. |
| 2 | As a student, I want to submit course documents for review so classmates can use approved files. | Submit a supported document with a department/year audience; show the submission in the pending review queue. |
| 3 | As a moderator, I want to approve or reject a submission so that only reviewed files appear to students. | Approve one submission and reject another with a reason; show the resulting status and audience-specific visibility. |
| 4 | As a student, I want to browse, preview, and download approved documents so I can use course resources. | Filter the library by department, year, or subject, preview a supported file, and download it through an authorized short-lived URL. |
| 5 | As a student, I want to offer a book and request a book from another student so we can arrange a handover. | Create a book listing, request it from another account, and show the donor accepting or declining the request. |

### Stretch goals (only after the minimum works)

- Use an S3 upload event to invoke `team14-check-document`, which checks file type, size, and signature before moving the file to pending or rejected storage. This validation is not malware scanning.
- Add Telegram notifications for review events and other useful account notifications in the AWS deployment.

## 3. Architecture

<!-- Required: replace YOUR_ARCHBOARD_SHARE_URL with the team's read-only Archboard link. Keep both lines below. -->
[Explore the architecture in Archboard](https://archboard.rathpisey.site/share/E8nSypgx6fJVzUsb7AppXA)

![Architecture diagram](../architecture/architecture.svg)

The current local development stack uses a Vue 3 frontend, a NestJS API, PostgreSQL, MinIO (an S3-compatible object store), and Redis. The AWS diagram is the planned deployment: S3 replaces MinIO, RDS hosts PostgreSQL, and an Application Load Balancer distributes API requests to two EC2 servers in separate Availability Zones. The AWS deployment has not been built yet. The local prototype currently sends file uploads through the API; the planned AWS flow uses pre-signed S3 URLs so large file transfers do not pass through the API servers.

### How a document upload moves through the architecture

1. A student opens the Vue frontend from `team14-frontend` and signs in.
2. The browser sends the document details and selected department/year audience to `team14-alb` over HTTPS.
3. `team14-alb` forwards the API request to `team14-web-api-a` or `team14-web-api-b`. The API checks the student's identity and creates the submission metadata in `team14-db`.
4. The API returns a short-lived pre-signed upload URL for the private `team14-documents` bucket. The browser uploads the file directly to S3.
5. After moderator approval, the API only lists the document for students in its selected audience. Before a download, the API checks the student's access and returns a short-lived URL.
6. As a stretch goal, the S3 upload event invokes `team14-check-document` to check the file type, size, and signature and move it into the correct pending or rejected location.

### Design decisions

| Decision | Why | What we give up |
|---|---|---|
| Two Availability Zones for the API | The ALB can send API requests to the healthy EC2 server if one server or zone fails. | More compute cost and setup work than one server. |
| Single-AZ RDS PostgreSQL | PostgreSQL suits related student, department, subject, document, and book data. Single-AZ keeps the demo estimate lower. | RDS is a single point of failure; if its AZ fails, data-backed app features may stop until recovery. |
| No CloudFront | Our users are mainly at one school, so we are not adding a CDN to this demo. | The S3 static website endpoint uses HTTP, not HTTPS. The API uses HTTPS through the ALB, but frontend delivery is not encrypted. Use test accounts and files only until the frontend is served over HTTPS. |
| Pre-signed S3 file access | The API can authorize the student, then let the browser transfer file bytes directly to private S3. | Security depends on correct audience checks and short URL expiry. |
| Redis omitted from the AWS estimate | The local stack uses Redis for shared rate limits and upload quotas; we have not included a managed Redis service in the demo estimate. | Without shared Redis, those counters fall back to per-instance memory and are not consistent across both API servers. |

## 4. AWS services

| Service | Block name(s) | What it does in Techno Share | Why we chose it |
|---|---|---|---|
| Application Load Balancer | `team14-alb` | Sends API requests to healthy EC2 servers in two AZs. | Provides a single API entry point and health-based routing. |
| EC2 | `team14-web-api-a`, `team14-web-api-b` | Runs the NestJS API, authentication, moderation, and book workflows. | Lets us deploy the existing backend with control over its runtime. |
| RDS PostgreSQL | `team14-db` | Stores users, departments, subjects, document metadata, permissions, book listings, and requests. | SQL relationships and transactions fit this data. |
| S3 | `team14-documents`, `team14-frontend` | Stores private uploaded documents and static Vue files in separate buckets. | Object storage suits files and static assets; the documents bucket stays private. |
| Lambda (stretch goal) | `team14-check-document` | Checks an uploaded document after its S3 event and moves it to pending or rejected storage. | It runs only when an upload event occurs. |

## 5. Cost estimate

Estimate for one month in `ap-southeast-1` (Asia Pacific, Singapore), using the AWS Pricing Calculator:

- **Shared estimate link:** <paste your AWS Pricing Calculator share link>
- **Monthly total:** **$61.36** for 24/7 use
- **Three largest line items:** RDS PostgreSQL ($23.20), two EC2 instances ($19.27), and the ALB ($18.63)

| Item | Settings | Monthly cost (USD) |
|---|---|---:|
| Application Load Balancer | 1 ALB | $18.63 |
| EC2 | 2 × t3.micro, 730 hours each | $19.27 |
| RDS PostgreSQL | 1 × db.t3.micro, Single-AZ, 20 GB | $23.20 |
| S3 | 10 GB total assumed across documents and frontend, low request volume | $0.26 |
| Lambda | Low request volume, within the estimate's free allowance | $0.00 |

![Pricing Calculator estimate summary](images/01-cost-estimate.png)

The estimate is $11.36 above the Learner Lab's $50 budget if every resource runs all month. We will stop compute when we are not working and remove the ALB and other resources when the demo is over. The S3 estimate assumes 10 GB combined across both buckets; we will confirm that the calculator entry includes the frontend bucket. Redis is not included in this estimate.

## 6. Team and roles

| Member | Student ID | Role | Owns | Backup for |
|---|---|---|---|---|
| Peng Seyha | e20220620 | Infrastructure | VPC, subnets, ALB, EC2 deployment | <name> |
| Oun Rithi | e20220420 | Backend | NestJS API, PostgreSQL, authorization, Lambda | <name> |
| Rom Tola| e20220305 | Frontend | Vue pages, document and book flows, API integration | <name> |
| Thy Pharoth | e20220886 | Storage and file workflow | S3 buckets, upload/download flow, file validation | <name> |
| Sam Nangalex | e20220253 | Quality and documents | Review checks, Report, architecture diagram, proposal | <name> |

## 7. Risks

| Risk | What we will do |
|---|---|
| The $50 Learner Lab budget is exceeded. | Stop EC2 and RDS between work sessions, remove the ALB when it is not needed, and delete demo resources after the presentation. |
| The Single-AZ database fails. | Keep backups and state clearly that the API servers can survive one AZ outage but database-dependent features may not. |
| The S3 static website sends frontend files over HTTP. | Use test accounts and files only in this demo. Before using real student accounts or files, serve the frontend through an HTTPS endpoint such as Caddy behind the ALB. |
| File access is granted to the wrong department or year. | Check the audience on every API request before issuing a short-lived download or preview URL, and have a second team member review the access flow. |
| Two API servers enforce separate rate-limit and upload-quota counters without shared Redis. | Document this demo limitation and add a shared Redis service only if the team can include it in the design and estimate. |

## 8. Plan until the next milestone

| Task | Owner | Done when | Due |
|---|---|---|---|
| Align Archboard names and services with the proposal; capture the cost estimate | Sam Nangalex | The editable diagram, proposal, cost table, and screenshot use matching Team 14 names and settings | <date> |
| Build the VPC, two AZ subnet layout, security groups, and ALB | Peng Seyha | The ALB is associated with both public subnets and forwards HTTPS requests to its targets | <date> |
| Deploy both EC2 API targets and connect the backend to PostgreSQL | Oun Rithi | Both targets pass health checks; registration, login, and document metadata work with RDS | <date> |
| Configure the private documents bucket and authorized upload/download flow | Thy Pharoth | The API issues short-lived URLs only after authorization; the browser can upload and download a test file | <date> |
| Complete the Vue student and moderator flows | Rom Tola | A student can submit and browse a document, and a moderator can approve or reject it | <date> |
| Add the S3-triggered document-check Lambda if time and budget allow | Thy Pharoth | A test upload triggers the function and a valid/invalid file is routed to the expected location | <date> |

---

## Before the leader sends

- [ ] Fill in the report author, submission date, task due dates, backup assignments, and calculator share link.
- [ ] Confirm the S3 estimate includes the frontend bucket.
- [ ] Make the Archboard block labels match the `team14-` names used here.
- [ ] Check that the embedded SVG and read-only share link show the same current design.
- [ ] Check the repository on the course website and fix anything marked Fix or Check.
- [ ] Merge the reviewed pull request; the leader sends the latest commit.
