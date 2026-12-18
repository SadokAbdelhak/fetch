"""GUI smoke test verifying MainWindow creation, metadata population, and mode switching."""

from src.core.analyzer import parse_info_dict
from src.ui.main_window import MainWindow


def test_main_window_smoke() -> None:
    app = MainWindow()
    try:
        app.update_idletasks()

        # Verify initial widgets & dependency badge
        assert app._deps.all_ready is True
        assert app._analyze_btn.cget("text") == "Analyze"

        # Simulate invalid URL click -> shows error banner cleanly without crashing
        app._url_entry.insert(0, "https://example.com/not-youtube")
        app._on_analyze_clicked()
        app.update_idletasks()
        assert app._banner.winfo_ismapped() == 1

        # Simulate metadata population
        sample_info = {
            "id": "YE7VzlLtp-4",
            "title": "Big Buck Bunny",
            "channel": "Blender Foundation",
            "duration": 60,
            "upload_date": "20080514",
            "description": "Open movie by Blender Institute.",
            "formats": [
                {
                    "format_id": "140",
                    "ext": "m4a",
                    "vcodec": "none",
                    "acodec": "mp4a.40.2",
                    "abr": 128,
                    "filesize": 960_000,
                },
                {
                    "format_id": "135",
                    "ext": "mp4",
                    "width": 854,
                    "height": 480,
                    "fps": 30,
                    "vcodec": "avc1.4d401f",
                    "acodec": "none",
                    "filesize": 4_500_000,
                },
            ],
        }
        meta = parse_info_dict(sample_info, "https://www.youtube.com/watch?v=YE7VzlLtp-4")
        app._populate_metadata(meta)
        app.update_idletasks()

        assert app._video_card.winfo_ismapped() == 1
        assert app._options_card.winfo_ismapped() == 1
        assert app._selected_video_option is not None
        assert "Estimated Size:" in app._est_size_badge.cget("text")

        # Toggle description open & closed
        app._description_widget.toggle()
        assert app._description_widget._expanded is True
        app._description_widget.toggle()
        assert app._description_widget._expanded is False

        # Switch to Audio Only mode and verify audio option updates
        app._mode_var.set("Audio Only")
        app._on_mode_changed("Audio Only")
        app.update_idletasks()
        assert app._selected_audio_option is not None
        assert "Download " in app._download_btn.cget("text")
    finally:
        app.destroy()
