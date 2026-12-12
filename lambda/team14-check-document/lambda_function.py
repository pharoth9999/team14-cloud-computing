"""team14-check-document: check a document a student uploaded, before an admin reviews it.

Trigger: S3 bucket team14-documents-<Account ID>, event types PUT and
Multipart upload completed, prefix incoming/.

The browser uploads the file straight to incoming/ with a presigned URL. This
function reads the file's size and its first 16 bytes, then moves the file to
pending/ (waiting for admin review) or to rejected/. It never reads the whole
file: the copy happens inside S3.

The allowed types, the 50 MB limit and the byte signatures are the same ones the
University Resource Sharing System API checks today (backend/src/modules/documents/utils/file-signature.ts).
Uses only boto3, so there is nothing to install.
"""
import urllib.parse

import boto3
from botocore.exceptions import ClientError

s3 = boto3.client('s3')

INCOMING = 'incoming/'
ACCEPTED = 'pending/'
REJECTED = 'rejected/'
MAX_BYTES = 50 * 1024 * 1024  # the app's per-file limit

# What the first bytes of each allowed type must be. A renamed file fails here.
PDF = b'%PDF-'
ZIP = b'PK\x03\x04'                        # .docx, .pptx and .zip are all ZIP files
OLE = b'\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1'  # old .doc and .ppt
JPEG = b'\xff\xd8\xff'
PNG = b'\x89PNG\r\n\x1a\n'
RAR = b'Rar!\x1a\x07'

SIGNATURES = {
    '.pdf': PDF,
    '.docx': ZIP, '.pptx': ZIP, '.zip': ZIP,
    '.doc': OLE, '.ppt': OLE,
    '.jpg': JPEG, '.jpeg': JPEG, '.png': PNG,
    '.rar': RAR,
}


def problem_with(name, size, head):
    """Return None when the file is acceptable, otherwise the reason it is not."""
    ext = '.' + name.rsplit('.', 1)[-1].lower() if '.' in name else ''
    expected = SIGNATURES.get(ext)
    if expected is None:
        return f'type {ext or "(no extension)"} is not allowed'
    if size == 0:
        return 'the file is empty'
    if size > MAX_BYTES:
        return f'larger than {MAX_BYTES // (1024 * 1024)} MB'
    if not head.startswith(expected):
        return f'the content is not really {ext}'
    return None


def lambda_handler(event, context):
    for record in event['Records']:
        bucket = record['s3']['bucket']['name']
        key = urllib.parse.unquote_plus(record['s3']['object']['key'])  # incoming/<id>/notes.pdf

        if not key.startswith(INCOMING):
            print(f'skipped {key}: not in {INCOMING}')
            continue

        try:
            size = s3.head_object(Bucket=bucket, Key=key)['ContentLength']
        except ClientError:
            print(f'already handled {key}')  # S3 can deliver the same event twice
            continue

        head = b''
        if size > 0:  # a range read of an empty object is an error
            head = s3.get_object(Bucket=bucket, Key=key, Range='bytes=0-15')['Body'].read()

        rest = key[len(INCOMING):]  # <id>/notes.pdf
        reason = problem_with(rest.split('/')[-1], size, head)
        target = (ACCEPTED if reason is None else REJECTED) + rest

        s3.copy_object(Bucket=bucket, Key=target, CopySource={'Bucket': bucket, 'Key': key})
        s3.delete_object(Bucket=bucket, Key=key)

        if reason is None:
            print(f'accepted {key} ({size} bytes) -> {target}')
        else:
            print(f'rejected {key} ({size} bytes): {reason} -> {target}')
