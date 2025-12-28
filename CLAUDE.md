# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.
# 与用户交流始终使用中文。

## Project Overview

This is a YOLO-based security monitoring system that detects door access violations in real-time. It monitors multiple doors simultaneously, tracks people passing through, detects warning light states, and automatically saves violation video clips.

## Common Commands

### Development Setup
```bash
# Install dependencies (recommended: use uv)
uv sync

# Alternative: use pip
pip install -e .
```

### Running the System

```bash
# Initialize configuration (first time or re-configure)
python main.py init

# Run with web interface
python main.py run --web

# Run in command-line mode only
python main.py run

# Test with a local video file
python main.py test --video <path_to_video>

# Display current configuration
python main.py config --show
```

### Web Interface

Access at `http://localhost:8080` (or configured port). Routes:
- `/` - Auto-redirects to init or monitor page
- `/init` - Initial configuration page (annotate detection areas)
- `/monitor` - Real-time monitoring dashboard
- `/violations` - Violation history list

## Architecture

### Layered Module Design

```
Video Input Layer    → core/video_input.py (handles camera streams and video files)
YOLO Detection Layer → core/detector.py (object detection)
Object Tracking Layer→ core/tracker.py (DeepSORT multi-object tracking with door-specific trackers)
Violation Detection  → core/violation_detector.py (strategy pattern for rule evaluation)
Video Buffer Layer   → core/video_buffer.py (circular buffer, saves violation clips)
Monitor Engine       → core/monitor_engine.py (orchestrates all layers)
```

### Key Components

**MonitorEngine** (`core/monitor_engine.py`)
- Main orchestrator that coordinates all components
- Runs detection loop with FPS control
- Maintains current frame for web streaming
- Thread-safe frame access for web video feed

**ViolationDetector** (`core/violation_detector.py`)
- Manages violation rules using strategy pattern
- Each rule is a `BaseViolationRule` subclass in `rules/`
- Evaluates all enabled rules per door per frame
- Returns `ViolationEvent` objects when violations detected

**ConfigManager** (`config/config_manager.py`)
- Pydantic-based configuration management
- All configuration stored in `config.json`
- Validates on load, ensures paths exist on save

**Video Buffer** (`core/video_buffer.py`)
- Maintains circular buffer of N seconds (default 10)
- Saves violation clips synchronously when triggered
- Memory-limited via `max_buffer_size_mb`

### Adding New Violation Rules

The system uses a strategy pattern for extensibility. To add a new rule:

1. Create `rules/<rule_name>_rule.py` inheriting from `BaseViolationRule`
2. Implement required methods:
   - `get_rule_description()` - Human-readable description
   - `check_violation(context)` - Return `ViolationEvent` or None

3. Register in `core/violation_detector.py::_init_rules()`:
```python
elif rule_name == 'your_rule':
    from rules.your_rule import YourRule
    rule = YourRule(enabled=enabled, parameters=parameters)
    self.rules.append(rule)
```

4. Add to `config.json` under `violation_rules` array

### Context Passed to Rules

The `context` dict in `check_violation()` contains:
- `door_id` - Door identifier
- `door_is_open` - Boolean from door_open class detection
- `warning_light_detected` - Boolean from warning_light class detection
- `passing_count` - Count from door tracker
- `entering_count` - People entering count
- `leaving_count` - People leaving count
- `detections` - List of `DetectionResult` objects

### YOLO Model Requirements

Model must detect these classes:
- `0: door_open` - Door in open state
- `1: person` - People
- `2: warning_light` - Warning light (on state)

Place model file in `models/yolo_model.pt` (or configure path in config.json)

### Door-Specific Tracking

Each door gets its own tracker via `tracker.add_door_tracker(door_id, door_area)`. The tracker:
- Counts people entering/leaving through specific doors
- Uses line-crossing detection (centroid crosses door region boundary)
- Maintains directionality for counting

### FPS Control

Two independent FPS controls:
- `detection_fps` (config): Limits detection processing rate. Set <= 0 for unlimited
- Video streaming (web): As fast as possible via `generate_video_frames()`, minimal 1ms sleep to prevent 100% CPU

### Configuration Structure

Key config sections:
- `detection_area` - YOLO detection ROI (x1,y1,x2,y2)
- `doors[]` - Array of door configs with `door_area` and `warning_light_area`
- `video_source` - Type ('camera'/'file') and path/URL
- `violation_rules[]` - Rule configs with enabled flag and parameters
- `detection_confidence` - YOLO confidence threshold
- `buffer_duration` - Seconds of pre-violation video to save

### Web API Endpoints

Initialization:
- `POST /api/init/get_first_frame` - Get first frame for annotation
- `POST /api/init/save_config` - Save initial config
- `GET /api/system/gpu_status` - Check CUDA availability

Monitoring:
- `POST /api/monitor/start` - Start monitoring in background thread
- `POST /api/monitor/stop` - Stop monitoring
- `GET /api/monitor/status` - Get runtime stats
- `GET /api/monitor/video_feed` - MJPEG stream

Violations:
- `GET /api/violations/list?limit=N` - Get violation history
- `GET /api/violations/video/<filename>` - Stream saved violation video

Config:
- `GET /api/config` - Get current config
- `PUT /api/config` - Update config

## Important Notes

- **Video source handling**: `VideoInput` abstracts both RTSP/HTTP camera streams and local video files
- **Thread safety**: MonitorEngine uses locks for current frame access from web thread
- **GPU acceleration**: Automatically uses CUDA if available; check via `/api/system/gpu_status`
- **Violation videos**: Only filenames stored in history, full paths constructed at serve time
- **Detection area optimization**: Smaller detection_area = faster YOLO inference
- **Default FPS**: 10fps is default for detection (configurable), web streaming is unlimited
