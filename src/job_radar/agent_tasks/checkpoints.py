"""PostgreSQL LangGraph persistence compatible with Windows' Proactor event loop.

The official synchronous saver is moved off the event loop. A connection belongs
to one invocation and its internal lock serializes checkpoint operations.
"""

import asyncio
from contextlib import asynccontextmanager

import psycopg
from langgraph.checkpoint.postgres import PostgresSaver
from psycopg.rows import dict_row
from sqlalchemy.engine import make_url


class ThreadedPostgresSaver(PostgresSaver):
    async def aget_tuple(self, config):
        return await asyncio.to_thread(self.get_tuple, config)

    async def aput(self, config, checkpoint, metadata, new_versions):
        return await asyncio.to_thread(self.put, config, checkpoint, metadata, new_versions)

    async def aput_writes(self, config, writes, task_id, task_path=""):
        await asyncio.to_thread(self.put_writes, config, writes, task_id, task_path)

    async def alist(self, config, *, filter=None, before=None, limit=None):
        rows = await asyncio.to_thread(lambda: list(self.list(config, filter=filter, before=before, limit=limit)))
        for row in rows:
            yield row

    async def adelete_thread(self, thread_id):
        await asyncio.to_thread(self.delete_thread, thread_id)


@asynccontextmanager
async def postgres_checkpointer(database_url):
    url = make_url(database_url).set(drivername="postgresql").render_as_string(hide_password=False)
    connection = await asyncio.to_thread(psycopg.connect, url, autocommit=True,
                                         prepare_threshold=0, row_factory=dict_row, connect_timeout=10)
    try:
        saver = ThreadedPostgresSaver(connection)

        def setup():
            # setup() runs nontransactional CREATE INDEX CONCURRENTLY migrations.
            connection.execute("SELECT pg_advisory_lock(706190020)")
            try:
                saver.setup()
            finally:
                connection.execute("SELECT pg_advisory_unlock(706190020)")

        await asyncio.to_thread(setup)
        yield saver
    finally:
        await asyncio.to_thread(connection.close)
