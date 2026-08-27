import cv2


def extract_person_embedding(frame, bbox):
    """Extract color histogram as person signature for re-identification"""
    if frame is None:
        return None

    x1, y1, x2, y2 = bbox
    x1, y1 = max(0, x1), max(0, y1)
    x2, y2 = min(frame.shape[1], x2), min(frame.shape[0], y2)

    if x2 <= x1 or y2 <= y1:
        return None

    roi = frame[y1:y2, x1:x2]
    hist = cv2.calcHist([roi], [0, 1, 2], None, [8, 8, 8],
                        [0, 256, 0, 256, 0, 256])
    return cv2.normalize(hist, hist).flatten()


def compare_embeddings(emb1, emb2, threshold=0.3):
    """Compare two embeddings using Bhattacharyya distance"""
    if emb1 is None or emb2 is None:
        return 1.0
    distance = cv2.compareHist(emb1, emb2, cv2.HISTCMP_BHATTACHARYYA)
    return distance < threshold
