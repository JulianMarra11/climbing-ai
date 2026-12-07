"""Draw a climber's pose, hip trail and coaching tips onto video frames."""
import cv2

FONT = cv2.FONT_HERSHEY_SIMPLEX  # OpenCV's built-in fonts only draw plain ASCII
TIP_SECONDS = 4.0  # how long each tip stays on screen

# Landmark numbers are MediaPipe's left/right shoulder, elbow, wrist,
# hip, knee, ankle, heel and toe indices.
BONES = [(11, 12), (11, 13), (13, 15), (12, 14), (14, 16),
         (11, 23), (12, 24), (23, 24), (23, 25), (25, 27),
         (24, 26), (26, 28), (27, 29), (29, 31), (28, 30), (30, 32)]


def draw_pose(frame, landmarks, trail):
    height, width = frame.shape[:2]
    points = {}
    for index, mark in enumerate(landmarks):
        if (mark.visibility >= 0.5 and mark.presence >= 0.5
                and 0 <= mark.x < 1 and 0 <= mark.y < 1):
            points[index] = (int(mark.x * width), int(mark.y * height))
    for start, end in BONES:
        if start in points and end in points:
            cv2.line(frame, points[start], points[end], (0, 200, 0), 3)
    for index in range(11, 33):
        if index in points:
            cv2.circle(frame, points[index], 4, (255, 255, 255), -1)
    if 23 in points and 24 in points:
        x1, y1 = points[23]
        x2, y2 = points[24]
        trail.append(((x1 + x2) // 2, (y1 + y2) // 2))
        for a, b in zip(trail, list(trail)[1:]):
            cv2.line(frame, a, b, (0, 165, 255), 3)
    else:
        trail.clear()


def tip_windows(tips, duration_s, show_s=TIP_SECONDS):
    """When to show each tip, as (start_s, end_s, message). A tip with a time shows
    from then for show_s seconds; whole-climb tips (time None) show at the end."""
    windows = []
    for tip in tips:
        start = tip["time_s"]
        if start is None:
            start = max(0.0, duration_s - show_s)
        windows.append((start, start + show_s, tip["message"]))
    return windows


def messages_at(windows, t_s):
    """The messages to show at t_s seconds into the clip."""
    return [message for start, end, message in windows if start <= t_s < end]


def wrap_text(text, max_width, scale, thickness):
    """Split text into lines no wider than max_width pixels (a single long word
    still gets its own line). Measures with cv2.getTextSize, since letters differ in width."""
    lines = []
    line = ""
    for word in text.split():
        candidate = f"{line} {word}" if line else word
        if line and cv2.getTextSize(candidate, FONT, scale, thickness)[0][0] > max_width:
            lines.append(line)
            line = word
        else:
            line = candidate
    if line:
        lines.append(line)
    return lines


def draw_tips(frame, messages):
    """Draw messages as white text on a dark band across the top of the frame."""
    if not messages:
        return
    height, width = frame.shape[:2]
    scale = max(0.4, width / 1400)  # text grows with the video, but stays readable when small
    thickness = max(1, round(scale * 2))
    line_height = round(cv2.getTextSize("Ag", FONT, scale, thickness)[0][1] * 1.8)
    margin = line_height // 2
    lines = []
    for message in messages:
        if lines:
            lines.append("")  # a gap between tips
        lines += wrap_text(message, width - 2 * margin, scale, thickness)
    band_bottom = min(height, margin * 2 + line_height * len(lines))
    # Darken the band to 35% instead of painting it black, so the climb shows through.
    band = frame[:band_bottom]
    band[:] = (band * 0.35).astype(band.dtype)
    for i, line in enumerate(lines):
        baseline = margin + line_height * (i + 1) - line_height // 3
        cv2.putText(frame, line, (margin, baseline), FONT, scale, (255, 255, 255),
                    thickness, cv2.LINE_AA)
