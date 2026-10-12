import asyncio
import json
import unittest
from unittest.mock import patch

import server


class WetLabStreamTests(unittest.TestCase):
    def test_stream_sends_progress_then_final_report(self):
        result = {"status": "failed", "error_message": "Target not found."}

        def run_with_progress(gene_name, progress_callback):
            self.assertEqual(gene_name, "BARF")
            progress_callback("Looking up human gene BARF in UniProt.")
            return result

        async def consume_stream():
            response = await server.stream_wet_lab_simulation(
                server.SimulationRequest(gene_name="BARF")
            )
            frames = [
                frame
                async for frame in response.body_iterator
            ]
            return response, frames

        with patch("server.run_docking", side_effect=run_with_progress):
            response, frames = asyncio.run(consume_stream())

        events = [
            json.loads(frame.removeprefix("data: ").strip())
            for frame in frames
        ]
        self.assertEqual(response.media_type, "text/event-stream")
        self.assertEqual(
            events,
            [
                {"type": "progress", "message": "Looking up human gene BARF in UniProt."},
                {"type": "complete", "result": result},
            ],
        )


if __name__ == "__main__":
    unittest.main()
