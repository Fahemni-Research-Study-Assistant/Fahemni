import uuid

from app.services.redis_client import get_redis


IMPORT_TTL = 24 * 60 * 60


def create_import(total: int, owner_id=None) -> str:
    """Create a new import session."""
    if total <= 0:
        raise ValueError("Total must be positive")

    import_id = str(uuid.uuid4())
    redis = get_redis()
    key = f"import:{import_id}"

    redis.hset(
        key,
        mapping={
            "total": total,
            "registered": 0,
            "imported": 0,
            "duplicates": 0,
            "failed": 0,
            "rejected": 0,
            **({"owner": str(owner_id)} if owner_id else {}),
            },
    )
    redis.expire(key, IMPORT_TTL)

    return import_id




def import_owner(import_id: str) -> str | None:
    """The user who started an import; None for an unknown import."""
    owner = get_redis().hget(f"import:{import_id}", "owner")
    return owner.decode() if owner else None


def get_import_progress(import_id: str) -> dict:
    """Return the current progress of an import."""
    redis = get_redis()
    data = redis.hgetall(f"import:{import_id}")

    if not data:
        raise ValueError("Import session not found")

    total = int(data[b"total"])
    imported = int(data[b"imported"])
    duplicates = int(data[b"duplicates"])
    failed = int(data[b"failed"])
    rejected = int(data.get(b"rejected", b"0"))

    processed = imported + duplicates + failed + rejected
    pending = max(total - processed, 0)

    return {
        "import_id": import_id,
        "total": total,
        "processed": processed,
        "imported": imported,
        "duplicates": duplicates,
        "failed": failed,
        "rejected": rejected,
        "pending": pending,
        "progress_percent": round(processed / total * 100, 1),
    }

REJECT_FILE_SCRIPT = """
local session_key = KEYS[1]
local files_key = KEYS[2]

local file_id = ARGV[1]
local ttl = tonumber(ARGV[2])

if redis.call('EXISTS', session_key) == 0 then
    return -1
end

if redis.call('HEXISTS', files_key, file_id) == 1 then
    return 0
end

local total = tonumber(redis.call('HGET', session_key, 'total'))
local registered = tonumber(
    redis.call('HGET', session_key, 'registered') or '0'
)

if registered >= total then
    return -2
end

redis.call('HSET', files_key, file_id, 'rejected')
redis.call('HINCRBY', session_key, 'registered', 1)
redis.call('HINCRBY', session_key, 'rejected', 1)

redis.call('EXPIRE', files_key, ttl)
redis.call('EXPIRE', session_key, ttl)

return 1
"""


def reject_file(import_id: str, file_id: str) -> bool:
    """Record an upload rejected before worker registration."""
    redis = get_redis()
    key = f"import:{import_id}"

    result = redis.eval(
        REJECT_FILE_SCRIPT,
        2,
        key,
        f"{key}:files",
        file_id,
        IMPORT_TTL,
    )

    if result == -1:
        raise ValueError("Import session not found")

    if result == -2:
        raise ValueError("Import session is full")

    return result == 1

COMPLETE_FILE_SCRIPT = """
local session_key = KEYS[1]
local files_key = KEYS[2]
local jobs_key = KEYS[3]

local file_id = ARGV[1]
local status = ARGV[2]
local job_id = ARGV[3]
local ttl = tonumber(ARGV[4])

if redis.call('EXISTS', session_key) == 0 then
    return -1
end

local current = redis.call('HGET', files_key, file_id)

if not current then
    return -3
end

if current == 'imported'
    or current == 'duplicates'
    or current == 'failed' then
    return 0
end

if current ~= 'processing' then
    return -4
end

local assigned_job_id = redis.call('HGET', jobs_key, file_id)

if not assigned_job_id or assigned_job_id ~= job_id then
    return 0
end

local total = tonumber(redis.call('HGET', session_key, 'total'))
local imported = tonumber(redis.call('HGET', session_key, 'imported'))
local duplicates = tonumber(redis.call('HGET', session_key, 'duplicates'))
local failed = tonumber(redis.call('HGET', session_key, 'failed'))
local rejected = tonumber(
    redis.call('HGET', session_key, 'rejected') or '0'
)
if imported + duplicates + failed + rejected >= total then
    return -2
end

redis.call('HSET', files_key, file_id, status)
redis.call('HINCRBY', session_key, status, 1)
redis.call('HSET', KEYS[4], file_id, ARGV[5])
redis.call('EXPIRE', KEYS[4], ttl)
redis.call('EXPIRE', files_key, ttl)
redis.call('EXPIRE', jobs_key, ttl)
redis.call('EXPIRE', session_key, ttl)

return 1
"""


def complete_file(
    import_id: str,
    file_id: str,
    status: str,
    job_id: str,
    paper_id: str = "",
) -> bool:
    """Complete a processing file only if the RQ job still owns it."""
    if status not in {"imported", "duplicates", "failed"}:
        raise ValueError("Invalid import status")

    if not job_id:
        raise ValueError("Job ID must not be empty")

    redis = get_redis()
    key = f"import:{import_id}"

    result = redis.eval(
        COMPLETE_FILE_SCRIPT,
        4,
        key,
        f"{key}:files",
        f"{key}:jobs",
        f"{key}:papers",
        file_id,
        status,
        job_id,
        IMPORT_TTL,
        paper_id,
    )

    if result == -1:
        raise ValueError("Import session not found")

    if result == -2:
        raise ValueError("Import session is already complete")

    if result == -3:
        raise ValueError("File is not registered")

    if result == -4:
        raise ValueError("Invalid file state")

    return result == 1


FAIL_QUEUED_FILE_SCRIPT = """
local session_key = KEYS[1]
local files_key = KEYS[2]
local jobs_key = KEYS[3]

local file_id = ARGV[1]
local job_id = ARGV[2]
local ttl = tonumber(ARGV[3])

if redis.call('EXISTS', session_key) == 0 then
    return -1
end

local current = redis.call('HGET', files_key, file_id)

if not current then
    return -3
end

if current ~= 'queued' then
    return 0
end

local assigned_job_id = redis.call('HGET', jobs_key, file_id)

if not assigned_job_id or assigned_job_id ~= job_id then
    return 0
end

redis.call('HSET', files_key, file_id, 'failed')
redis.call('HINCRBY', session_key, 'failed', 1)

redis.call('EXPIRE', files_key, ttl)
redis.call('EXPIRE', jobs_key, ttl)
redis.call('EXPIRE', session_key, ttl)

return 1
"""


def fail_queued_file(
    import_id: str,
    file_id: str,
    job_id: str,
) -> bool:
    """Mark a queued file as failed if the assigned job still owns it."""

    if not job_id:
        raise ValueError("Job ID must not be empty")

    redis = get_redis()
    session_key = f"import:{import_id}"

    result = redis.eval(
        FAIL_QUEUED_FILE_SCRIPT,
        3,
        session_key,
        f"{session_key}:files",
        f"{session_key}:jobs",
        file_id,
        job_id,
        IMPORT_TTL,
    )

    if result == -1:
        raise ValueError("Import session not found")

    if result == -3:
        raise ValueError("File is not registered")

    return result == 1


REGISTER_FILE_SCRIPT = """
local session_key = KEYS[1]
local files_key = KEYS[2]
local file_id = ARGV[1]
local ttl = tonumber(ARGV[2])

if redis.call('EXISTS', session_key) == 0 then
    return -1
end

if redis.call('HEXISTS', files_key, file_id) == 1 then
    return 0
end

local total = tonumber(redis.call('HGET', session_key, 'total'))
local registered = tonumber(
    redis.call('HGET', session_key, 'registered') or '0'
)

if registered >= total then
    return -2
end

redis.call('HSET', files_key, file_id, 'queued')
redis.call('HINCRBY', session_key, 'registered', 1)
redis.call('EXPIRE', files_key, ttl)
redis.call('EXPIRE', session_key, ttl)

return 1
"""


def register_file(import_id: str, file_id: str) -> bool:
    """Register one PDF in an import session exactly once."""
    redis = get_redis()
    key = f"import:{import_id}"

    result = redis.eval(
        REGISTER_FILE_SCRIPT,
        2,
        key,
        f"{key}:files",
        file_id,
        IMPORT_TTL,
    )

    if result == -1:
        raise ValueError("Import session not found")

    if result == -2:
        raise ValueError("Import session is full")

    return result == 1


def get_import_files(import_id: str) -> dict:
    """Return the individual statuses of files in an import session."""
    redis = get_redis()
    session_key = f"import:{import_id}"

    if not redis.exists(session_key):
        raise ValueError("Import session not found")

    files = redis.hgetall(f"{session_key}:files")
    papers = redis.hgetall(f"{session_key}:papers")

    return {
        "import_id": import_id,
        "files": [
            {
                "file_id": file_id.decode("utf-8"),
                "status": status.decode("utf-8"),
                "paper_id": papers.get(file_id, b"").decode("utf-8") or None,
            }
            for file_id, status in files.items()
        ],
    }


START_PROCESSING_SCRIPT = """
local session_key = KEYS[1]
local files_key = KEYS[2]
local jobs_key = KEYS[3]

local file_id = ARGV[1]
local job_id = ARGV[2]
local ttl = tonumber(ARGV[3])

if redis.call('EXISTS', session_key) == 0 then
    return -1
end

local current = redis.call('HGET', files_key, file_id)

if not current then
    return -2
end

if current ~= 'queued' then
    return 0
end

local assigned_job_id = redis.call('HGET', jobs_key, file_id)

if not assigned_job_id or assigned_job_id ~= job_id then
    return 0
end

redis.call('HSET', files_key, file_id, 'processing')
redis.call('EXPIRE', files_key, ttl)
redis.call('EXPIRE', jobs_key, ttl)
redis.call('EXPIRE', session_key, ttl)

return 1
"""


def start_processing(
    import_id: str,
    file_id: str,
    job_id: str,
) -> bool:
    """Claim a queued file only if the RQ job ID matches."""
    if not job_id:
        raise ValueError("Job ID must not be empty")

    redis = get_redis()
    session_key = f"import:{import_id}"

    result = redis.eval(
        START_PROCESSING_SCRIPT,
        3,
        session_key,
        f"{session_key}:files",
        f"{session_key}:jobs",
        file_id,
        job_id,
        IMPORT_TTL,
    )

    if result == -1:
        raise ValueError("Import session not found")

    if result == -2:
        raise ValueError("File is not registered")

    return result == 1




ASSIGN_JOB_SCRIPT = """
local session_key = KEYS[1]
local files_key = KEYS[2]
local jobs_key = KEYS[3]

local file_id = ARGV[1]
local job_id = ARGV[2]
local ttl = tonumber(ARGV[3])

if redis.call('EXISTS', session_key) == 0 then
    return -1
end

if redis.call('HEXISTS', files_key, file_id) == 0 then
    return -2
end

local existing = redis.call('HGET', jobs_key, file_id)

if existing then
    if existing == job_id then
        return 0
    end
    return -3
end

redis.call('HSET', jobs_key, file_id, job_id)
redis.call('EXPIRE', jobs_key, ttl)
redis.call('EXPIRE', session_key, ttl)

return 1
"""


def assign_job(import_id: str, file_id: str, job_id: str) -> bool:
    """Associate a registered import file with its RQ job ID."""
    redis = get_redis()
    session_key = f"import:{import_id}"

    result = redis.eval(
        ASSIGN_JOB_SCRIPT,
        3,
        session_key,
        f"{session_key}:files",
        f"{session_key}:jobs",
        file_id,
        job_id,
        IMPORT_TTL,
    )

    if result == -1:
        raise ValueError("Import session not found")

    if result == -2:
        raise ValueError("File is not registered")

    if result == -3:
        raise ValueError("File already has a different job")

    return result == 1


PREPARE_RETRY_SCRIPT = """
local session_key = KEYS[1]
local files_key = KEYS[2]
local file_id = ARGV[1]
local ttl = tonumber(ARGV[2])

if redis.call('EXISTS', session_key) == 0 then
    return -1
end

local current = redis.call('HGET', files_key, file_id)

if not current then
    return -2
end

if current ~= 'processing' then
    return 0
end

redis.call('HSET', files_key, file_id, 'retry_pending')
redis.call('EXPIRE', files_key, ttl)
redis.call('EXPIRE', session_key, ttl)

return 1
"""


def prepare_retry(import_id: str, file_id: str) -> bool:
    """Move an interrupted processing file to retry_pending.

    Caller must first verify that the previous worker is inactive.
    """
    redis = get_redis()
    session_key = f"import:{import_id}"

    result = redis.eval(
        PREPARE_RETRY_SCRIPT,
        2,
        session_key,
        f"{session_key}:files",
        file_id,
        IMPORT_TTL,
    )

    if result == -1:
        raise ValueError("Import session not found")

    if result == -2:
        raise ValueError("File is not registered")

    return result == 1


REQUEUE_FILE_SCRIPT = """
local session_key = KEYS[1]
local files_key = KEYS[2]
local file_id = ARGV[1]
local ttl = tonumber(ARGV[2])

if redis.call('EXISTS', session_key) == 0 then
    return -1
end

local current = redis.call('HGET', files_key, file_id)

if not current then
    return -2
end

if current ~= 'retry_pending' then
    return 0
end

redis.call('HSET', files_key, file_id, 'queued')
redis.call('EXPIRE', files_key, ttl)
redis.call('EXPIRE', session_key, ttl)

return 1
"""


def requeue_file(import_id: str, file_id: str) -> bool:
    """Atomically move a retry-pending file back to queued."""
    redis = get_redis()
    session_key = f"import:{import_id}"

    result = redis.eval(
        REQUEUE_FILE_SCRIPT,
        2,
        session_key,
        f"{session_key}:files",
        file_id,
        IMPORT_TTL,
    )

    if result == -1:
        raise ValueError("Import session not found")

    if result == -2:
        raise ValueError("File is not registered")

    return result == 1


REPLACE_RETRY_JOB_SCRIPT = """
local session_key = KEYS[1]
local files_key = KEYS[2]
local jobs_key = KEYS[3]

local file_id = ARGV[1]
local previous_job_id = ARGV[2]
local new_job_id = ARGV[3]
local ttl = tonumber(ARGV[4])

if redis.call('EXISTS', session_key) == 0 then
    return -1
end

local current_status = redis.call('HGET', files_key, file_id)

if not current_status then
    return -2
end

if current_status ~= 'retry_pending' then
    return -3
end

local existing_job_id = redis.call('HGET', jobs_key, file_id)

if existing_job_id == new_job_id
    and previous_job_id ~= new_job_id then
    return 0
end

if existing_job_id ~= previous_job_id then
    return -4
end

if previous_job_id == new_job_id then
    return -5
end

redis.call('HSET', jobs_key, file_id, new_job_id)

redis.call('EXPIRE', jobs_key, ttl)
redis.call('EXPIRE', files_key, ttl)
redis.call('EXPIRE', session_key, ttl)

return 1
"""


def replace_retry_job(
    import_id: str,
    file_id: str,
    previous_job_id: str,
    new_job_id: str,
) -> bool:
    """Atomically replace a retry-pending file's RQ job ID."""
    if not previous_job_id or not new_job_id:
        raise ValueError("Job IDs must not be empty")

    redis = get_redis()
    session_key = f"import:{import_id}"

    result = redis.eval(
        REPLACE_RETRY_JOB_SCRIPT,
        3,
        session_key,
        f"{session_key}:files",
        f"{session_key}:jobs",
        file_id,
        previous_job_id,
        new_job_id,
        IMPORT_TTL,
    )

    if result == -1:
        raise ValueError("Import session not found")

    if result == -2:
        raise ValueError("File is not registered")

    if result == -3:
        raise ValueError("File is not retry pending")

    if result == -4:
        raise ValueError("Previous job ID does not match")

    if result == -5:
        raise ValueError("Replacement job ID must be different")

    return result == 1
