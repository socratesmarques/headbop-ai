import threading
from headbop.render_queue import RenderQueue


def test_premium_overtakes_waiting_free_but_not_running_job():
    queue = RenderQueue(60)
    started, release = threading.Event(), threading.Event()
    order = []
    def running():
        started.set()
        assert release.wait(5)
        order.append('running')
    queue.submit(running)
    assert started.wait(5)
    queue.submit(order.append, 'free')
    queue.submit(order.append, 'premium1', premium=True)
    queue.submit(order.append, 'premium2', premium=True)
    release.set()
    queue.shutdown()
    assert order == ['running', 'premium1', 'premium2', 'free']


def test_aged_free_job_cannot_be_starved_and_errors_release_worker():
    queue = RenderQueue(0)
    started, release = threading.Event(), threading.Event()
    order = []
    def running():
        started.set()
        assert release.wait(5)
        raise ValueError('deliberate failure')
    failure = queue.submit(running)
    assert started.wait(5)
    queue.submit(order.append, 'free')
    queue.submit(order.append, 'premium', premium=True)
    release.set()
    queue.shutdown()
    assert isinstance(failure.exception(), ValueError)
    assert order == ['free', 'premium']
