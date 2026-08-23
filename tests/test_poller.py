import pytest
from igdc.ig.poller import Poller

class FakeRouter:
    def __init__(self): self.handled = []
    async def handle_thread(self, snap):
        self.handled.append(snap.thread_id); return 1

@pytest.mark.asyncio
async def test_tick_only_handles_threads_whose_activity_advanced(tmp_path):
    from igdc.ig.fake import FakeIGClient
    ig = FakeIGClient.from_file("tests/fixtures/inbox.json")
    router = FakeRouter()
    poller = Poller(ig=ig, router=router)
    assert await poller.tick() == 2            # first tick sees both threads
    router.handled.clear()
    assert await poller.tick() == 0            # nothing changed
    ig.send_text("t1", "new message")          # activity on t1 only
    await poller.tick()
    assert router.handled == ["t1"]

@pytest.mark.asyncio
async def test_errors_in_one_thread_do_not_abort_the_tick():
    from igdc.ig.fake import FakeIGClient
    class Boom(FakeRouter):
        async def handle_thread(self, snap):
            if snap.thread_id == "t2": raise RuntimeError("boom")
            self.handled.append(snap.thread_id); return 1
    ig = FakeIGClient.from_file("tests/fixtures/inbox.json")
    poller = Poller(ig=ig, router=Boom())
    await poller.tick()
    assert poller.router.handled == ["t1"]
