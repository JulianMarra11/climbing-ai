"""Draw a climber's pose and hip trail onto video frames."""
import cv2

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
