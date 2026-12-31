"""Run the frozen QA entry point with a numeric-only diagnostic for provider notices."""

import json
import os
import re
import time

import hs900_qa as qa
from hs900_common import D, save, stamp
from hs900_weekly import limited


def install():
    receive = qa.m.wire.Frames.recv

    def inspect_frame(self, *args, **kwargs):
        frame = receive(self, *args, **kwargs)
        event = json.loads(frame)
        method = event.get("method")
        if method in ("turn/completed", "error"):
            params = event.get("params") or {}
            error = (params.get("turn") or {}).get("error") or params.get("error")
            if error and limited(error):
                text = str(error).lower().replace("_", "").replace(" ", "")
                row = dict(
                    method=method,
                    at=stamp(),
                    pid=os.getpid(),
                    stage=self.root.parents[2].name,
                    key=self.root.parent.name,
                    attempt=self.root.name,
                    will_retry=params.get("willRetry") is True,
                    mentions_usage_limit="usagelimit" in text,
                    mentions_quota="quota" in text,
                    mentions_rate_limit="ratelimit" in text,
                    contains_429="429" in text,
                    separate_429=bool(re.search(r"(?<![0-9])429(?![0-9])", text)),
                )
                save(D / "ops/notices" / f"{time.time_ns()}.json", row)
        return frame

    # The unmodified meter installs its guard outside this observer. Pass through every frame.
    qa.m.wire.Frames.recv = inspect_frame


if __name__ == "__main__":
    os.umask(0o077)
    install()
    qa.main()
