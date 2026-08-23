import pytest
from igdc.ig.challenge import ChallengeManager, BridgeState
from igdc.ig.client import IGChallenge, IGRateLimited, IGError

@pytest.fixture
def mgr():
    notices = []
    m = ChallengeManager(on_notify=lambda text: notices.append(text))
    m.notices = notices
    return m

@pytest.mark.asyncio
async def test_challenge_pauses_and_alerts(mgr):
    assert await mgr.on_error(IGChallenge("code required")) is BridgeState.PAUSED_CHALLENGE
    assert any("code" in n.lower() for n in mgr.notices)

@pytest.mark.asyncio
async def test_rate_limit_pauses_without_retrying(mgr):
    assert await mgr.on_error(IGRateLimited("please wait")) is BridgeState.PAUSED_RATE_LIMIT

@pytest.mark.asyncio
async def test_ordinary_errors_do_not_pause_the_bridge(mgr):
    assert await mgr.on_error(IGError("transient")) is BridgeState.RUNNING

@pytest.mark.asyncio
async def test_code_is_only_accepted_while_a_challenge_is_open(mgr):
    assert await mgr.submit_code("123456") is False
    await mgr.on_error(IGChallenge("code required"))
    mgr.resolver = lambda code: True
    assert await mgr.submit_code("123456") is True
    assert mgr.state is BridgeState.RUNNING

@pytest.mark.asyncio
async def test_manual_pause_survives_a_resolved_challenge(mgr):
    mgr.pause("manual")
    await mgr.on_error(IGChallenge("x"))
    mgr.resolver = lambda code: True
    await mgr.submit_code("1")
    assert mgr.state is BridgeState.PAUSED_MANUAL

@pytest.mark.asyncio
async def test_a_code_with_nowhere_to_go_says_what_to_do_instead(mgr):
    """No password is stored anywhere in this project, so nothing here can
    answer a challenge. The alert has to hand the human the actual next step
    rather than silently swallowing the code."""
    await mgr.on_error(IGChallenge("code required"))
    assert await mgr.submit_code("123456") is False
    assert any("session login" in n for n in mgr.notices)

@pytest.mark.asyncio
async def test_resume_clears_a_rate_limit_pause(mgr):
    await mgr.on_error(IGRateLimited("please wait"))
    assert mgr.resume() is BridgeState.RUNNING
