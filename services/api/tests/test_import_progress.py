import pytest

from app.services import import_progress


class FakeRedis:
    def __init__(self):
        self.data = {}

    def hset(self, key, mapping):
        self.data[key] = {
            field.encode(): str(value).encode()
            for field, value in mapping.items()
        }

    def expire(self, key, seconds):
        return True

    def exists(self, key):
        return key in self.data

    def hincrby(self, key, field, amount):
        field = field.encode()
        current = int(self.data[key][field])
        self.data[key][field] = str(current + amount).encode()

    def hgetall(self, key):
        return self.data.get(key, {})

    def hsetnx(self, key, field, value):
        if key not in self.data:
            self.data[key] = {}
        field = field.encode()
        if field in self.data[key]:
            return 0
        self.data[key][field] = value.encode()
        return 1


@pytest.fixture
def fake_redis(monkeypatch):
    redis = FakeRedis()
    monkeypatch.setattr(import_progress, "get_redis", lambda: redis)
    return redis


def start_test_file(import_id, file_id):
    """Register a file and claim it with a test job."""
    job_id = f"job-{file_id}"
    assert import_progress.register_file(import_id, file_id) is True
    assert import_progress.assign_job(import_id, file_id, job_id) is True
    assert import_progress.start_processing(import_id, file_id, job_id) is True
    return job_id


def cleanup_import(redis, import_id):
    redis.delete(
        f"import:{import_id}",
        f"import:{import_id}:files",
        f"import:{import_id}:jobs",
    )


def test_create_import(fake_redis):
    import_id = import_progress.create_import(1000)
    result = import_progress.get_import_progress(import_id)
    assert result["total"] == 1000
    assert result["processed"] == 0
    assert result["pending"] == 1000
    assert result["progress_percent"] == 0


def test_update_import_progress():
    redis = import_progress.get_redis()
    import_id = import_progress.create_import(10)
    try:
        for i in range(6):
            file_id = f"imported-{i}"
            job_id = start_test_file(import_id, file_id)
            assert import_progress.complete_file(import_id, file_id, "imported", job_id)

        job_id = start_test_file(import_id, "duplicate-1")
        assert import_progress.complete_file(import_id, "duplicate-1", "duplicates", job_id)

        job_id = start_test_file(import_id, "failed-1")
        assert import_progress.complete_file(import_id, "failed-1", "failed", job_id)

        result = import_progress.get_import_progress(import_id)
        assert result["processed"] == 8
        assert result["imported"] == 6
        assert result["duplicates"] == 1
        assert result["failed"] == 1
        assert result["pending"] == 2
        assert result["progress_percent"] == 80.0
    finally:
        cleanup_import(redis, import_id)


def test_completed_import():
    redis = import_progress.get_redis()
    import_id = import_progress.create_import(2)
    try:
        job_1 = start_test_file(import_id, "file-1")
        job_2 = start_test_file(import_id, "file-2")
        assert import_progress.complete_file(import_id, "file-1", "imported", job_1)
        assert import_progress.complete_file(import_id, "file-2", "failed", job_2)
        result = import_progress.get_import_progress(import_id)
        assert result["progress_percent"] == 100.0
        assert result["pending"] == 0
    finally:
        cleanup_import(redis, import_id)


def test_invalid_status():
    with pytest.raises(ValueError, match="Invalid import status"):
        import_progress.complete_file("any-import", "any-file", "unknown", "test-job")


def test_update_missing_import():
    with pytest.raises(ValueError, match="Import session not found"):
        import_progress.complete_file("nonexistent", "file-1", "imported", "test-job")


def test_invalid_total(fake_redis):
    with pytest.raises(ValueError, match="Total must be positive"):
        import_progress.create_import(0)


def test_missing_import(fake_redis):
    with pytest.raises(ValueError, match="Import session not found"):
        import_progress.get_import_progress("nonexistent")


def test_complete_file_once_real_redis():
    redis = import_progress.get_redis()
    import_id = import_progress.create_import(2)
    try:
        job_id = start_test_file(import_id, "file-1")
        assert import_progress.complete_file(import_id, "file-1", "imported", job_id)
        assert not import_progress.complete_file(import_id, "file-1", "imported", job_id)
        result = import_progress.get_import_progress(import_id)
        assert result["imported"] == 1
        assert result["processed"] == 1
        assert result["pending"] == 1
    finally:
        cleanup_import(redis, import_id)


def test_file_cannot_change_final_status_real_redis():
    redis = import_progress.get_redis()
    import_id = import_progress.create_import(2)
    try:
        job_id = start_test_file(import_id, "file-1")
        assert import_progress.complete_file(import_id, "file-1", "failed", job_id)
        assert not import_progress.complete_file(import_id, "file-1", "imported", job_id)
        result = import_progress.get_import_progress(import_id)
        assert result["failed"] == 1
        assert result["imported"] == 0
    finally:
        cleanup_import(redis, import_id)


def test_processing_state_transitions():
    redis = import_progress.get_redis()
    import_id = import_progress.create_import(1)
    file_id = "processing-test-file"
    job_id = "processing-job"
    try:
        assert import_progress.register_file(import_id, file_id) is True
        assert import_progress.assign_job(import_id, file_id, job_id) is True
        assert import_progress.start_processing(import_id, file_id, job_id) is True

        files = import_progress.get_import_files(import_id)
        assert files["files"][0]["status"] == "processing"
        assert import_progress.start_processing(import_id, file_id, job_id) is False
        assert import_progress.complete_file(import_id, file_id, "imported", job_id) is True
        assert import_progress.start_processing(import_id, file_id, job_id) is False

        files = import_progress.get_import_files(import_id)
        assert files["files"][0]["status"] == "imported"
    finally:
        cleanup_import(redis, import_id)


def test_assign_job_once_real_redis():
    redis = import_progress.get_redis()
    import_id = import_progress.create_import(1)
    file_id = "job-assignment-test"
    job_id = "job-123"
    try:
        import_progress.register_file(import_id, file_id)
        assert import_progress.assign_job(import_id, file_id, job_id) is True
        assert import_progress.assign_job(import_id, file_id, job_id) is False
        with pytest.raises(ValueError, match="File already has a different job"):
            import_progress.assign_job(import_id, file_id, "job-456")
        stored_job_id = redis.hget(f"import:{import_id}:jobs", file_id)
        assert stored_job_id == job_id.encode()
    finally:
        cleanup_import(redis, import_id)


def test_prepare_retry_preserves_progress_counters():
    redis = import_progress.get_redis()
    import_id = import_progress.create_import(1)
    file_id = "retry-test-file"
    job_id = "retry-job"
    try:
        import_progress.register_file(import_id, file_id)
        import_progress.assign_job(import_id, file_id, job_id)
        import_progress.start_processing(import_id, file_id, job_id)
        assert import_progress.prepare_retry(import_id, file_id) is True
        files = import_progress.get_import_files(import_id)
        assert files["files"][0]["status"] == "retry_pending"
        progress = import_progress.get_import_progress(import_id)
        assert progress["processed"] == 0
        assert progress["failed"] == 0
        assert progress["pending"] == 1
        assert import_progress.prepare_retry(import_id, file_id) is False
        assert import_progress.start_processing(import_id, file_id, job_id) is False
    finally:
        cleanup_import(redis, import_id)


def test_requeue_retry_pending_file():
    redis = import_progress.get_redis()
    import_id = import_progress.create_import(1)
    file_id = "requeue-test-file"
    job_id = "requeue-job"
    try:
        import_progress.register_file(import_id, file_id)
        import_progress.assign_job(import_id, file_id, job_id)
        import_progress.start_processing(import_id, file_id, job_id)
        import_progress.prepare_retry(import_id, file_id)
        assert import_progress.requeue_file(import_id, file_id) is True
        files = import_progress.get_import_files(import_id)
        assert files["files"][0]["status"] == "queued"
        assert import_progress.requeue_file(import_id, file_id) is False
        assert import_progress.start_processing(import_id, file_id, job_id) is True
        progress = import_progress.get_import_progress(import_id)
        assert progress["processed"] == 0
        assert progress["failed"] == 0
        assert progress["pending"] == 1
    finally:
        cleanup_import(redis, import_id)


def test_replace_retry_job_requires_matching_previous_job():
    redis = import_progress.get_redis()
    import_id = import_progress.create_import(1)
    file_id = "retry-job-test"
    try:
        import_progress.register_file(import_id, file_id)
        import_progress.assign_job(import_id, file_id, "original-job")
        import_progress.start_processing(import_id, file_id, "original-job")
        import_progress.prepare_retry(import_id, file_id)
        with pytest.raises(ValueError, match="Previous job ID does not match"):
            import_progress.replace_retry_job(
                import_id, file_id, "wrong-job", "replacement-job"
            )
        assert import_progress.replace_retry_job(
            import_id, file_id, "original-job", "replacement-job"
        ) is True
        assert import_progress.replace_retry_job(
            import_id, file_id, "original-job", "replacement-job"
        ) is False
        assert redis.hget(f"import:{import_id}:jobs", file_id) == b"replacement-job"
        files = import_progress.get_import_files(import_id)
        assert files["files"][0]["status"] == "retry_pending"
        progress = import_progress.get_import_progress(import_id)
        assert progress["processed"] == 0
        assert progress["failed"] == 0
    finally:
        cleanup_import(redis, import_id)


def test_old_job_cannot_claim_requeued_file():
    redis = import_progress.get_redis()
    import_id = import_progress.create_import(1)
    file_id = "job-ownership-test"
    try:
        import_progress.register_file(import_id, file_id)
        import_progress.assign_job(import_id, file_id, "original-job")
        assert import_progress.start_processing(import_id, file_id, "original-job") is True
        import_progress.prepare_retry(import_id, file_id)
        import_progress.replace_retry_job(
            import_id, file_id, "original-job", "replacement-job"
        )
        import_progress.requeue_file(import_id, file_id)
        assert import_progress.start_processing(import_id, file_id, "original-job") is False
        assert import_progress.start_processing(import_id, file_id, "replacement-job") is True
        files = import_progress.get_import_files(import_id)
        assert files["files"][0]["status"] == "processing"
        progress = import_progress.get_import_progress(import_id)
        assert progress["processed"] == 0
        assert progress["failed"] == 0
    finally:
        cleanup_import(redis, import_id)


def test_old_job_cannot_complete_after_ownership_changes():
    redis = import_progress.get_redis()
    import_id = import_progress.create_import(1)
    file_id = "stale-completion-test"
    try:
        import_progress.register_file(import_id, file_id)
        import_progress.assign_job(import_id, file_id, "original-job")
        assert import_progress.start_processing(import_id, file_id, "original-job") is True

        # Simulate recovery and transfer ownership.
        assert import_progress.prepare_retry(import_id, file_id) is True
        assert import_progress.replace_retry_job(
            import_id, file_id, "original-job", "replacement-job"
        ) is True
        assert import_progress.requeue_file(import_id, file_id) is True
        assert import_progress.start_processing(import_id, file_id, "replacement-job") is True

        # The original worker must not complete the replacement's work.
        assert import_progress.complete_file(
            import_id, file_id, "imported", "original-job"
        ) is False
        progress = import_progress.get_import_progress(import_id)
        assert progress["processed"] == 0
        assert progress["imported"] == 0

        # Only the replacement job can complete the file.
        assert import_progress.complete_file(
            import_id, file_id, "imported", "replacement-job"
        ) is True
        progress = import_progress.get_import_progress(import_id)
        assert progress["processed"] == 1
        assert progress["imported"] == 1
    finally:
        cleanup_import(redis, import_id)

def test_rejected_file_counts_toward_progress():
    redis = import_progress.get_redis()
    import_id = import_progress.create_import(2)

    try:
        assert import_progress.reject_file(
            import_id, "rejected-file"
        ) is True

        result = import_progress.get_import_progress(import_id)

        assert result["rejected"] == 1
        assert result["processed"] == 1
        assert result["pending"] == 1
        assert result["progress_percent"] == 50.0

        files = import_progress.get_import_files(import_id)
        assert files["files"][0]["status"] == "rejected"

    finally:
        cleanup_import(redis, import_id)


def test_rejected_file_is_counted_only_once():
    redis = import_progress.get_redis()
    import_id = import_progress.create_import(2)

    try:
        assert import_progress.reject_file(
            import_id, "rejected-file"
        ) is True

        assert import_progress.reject_file(
            import_id, "rejected-file"
        ) is False

        result = import_progress.get_import_progress(import_id)

        assert result["rejected"] == 1
        assert result["processed"] == 1

    finally:
        cleanup_import(redis, import_id)
