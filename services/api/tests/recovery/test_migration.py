import importlib.util
from pathlib import Path
from uuid import uuid4
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import text
from app.database import engine


def test_forward_migration_preserves_existing_schema_and_rows():
    schema = 'migration_test_' + uuid4().hex
    with engine.connect() as connection:
        transaction = connection.begin()
        try:
            connection.execute(text(f'CREATE SCHEMA {schema}'))
            connection.execute(text(f'SET LOCAL search_path TO {schema}'))
            operations = Operations(MigrationContext.configure(connection))
            migrations = Path(__file__).parents[2] / 'migrations/versions'
            def migrate(filename):
                spec = importlib.util.spec_from_file_location('migration', migrations / filename)
                module = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(module)
                module.op = operations
                module.upgrade()
            migrate('89d83822a3d7_create_initial_database_tables.py')
            paper, passage, note, job = [str(uuid4()) for _ in range(4)]
            connection.execute(text('INSERT INTO papers (paper_id,filename,page_count) VALUES (:id,\'old.pdf\',1)'), {'id': paper})
            connection.execute(text('INSERT INTO passages (passage_id,paper_id,passage_number,page_number,source_id,text) VALUES (:passage,:paper,1,1,\'anchor\',\'preserved\')'), {'paper': paper, 'passage': passage})
            connection.execute(text('INSERT INTO notes (note_id,paper_id,passage_id,text) VALUES (:note,:paper,:passage,\'note\')'), {'note': note, 'paper': paper, 'passage': passage})
            connection.execute(text('INSERT INTO jobs (job_id,paper_id,job_type) VALUES (:job,:paper,\'extraction\')'), {'job': job, 'paper': paper})
            migrate('b71c3e990011_paper_import_identity.py')
            assert connection.execute(text('SELECT filename,doi,arxiv_id,content_hash FROM papers')).one() == ('old.pdf', None, None, None)
            assert connection.execute(text('SELECT source_id,text FROM passages')).one() == ('anchor', 'preserved')
            assert connection.execute(text('SELECT count(*) FROM notes')).scalar() == 1
            assert connection.execute(text('SELECT count(*) FROM jobs')).scalar() == 1
        finally:
            transaction.rollback()
