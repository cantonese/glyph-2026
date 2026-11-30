import numpy as np
from PIL import Image
from scipy.ndimage import distance_transform_edt
from skimage.morphology import skeletonize

def box_norm(a, S=64):
    """Crop to the ink box and resize to S×S (both axes: the box is the alignment)."""
    ys, xs = np.nonzero(a)
    crop = a[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    return np.asarray(Image.fromarray(crop.astype(np.uint8) * 255).resize((S, S), Image.BILINEAR)) > 100

def chamfer(q, c, S=64):
    """Symmetric mean distance between the skeletons of q and c after box alignment (lower is better)."""
    qs, cs = skeletonize(box_norm(q, S)), skeletonize(box_norm(c, S))
    if not qs.any() or not cs.any(): return 1e9
    dq, dc = distance_transform_edt(~qs), distance_transform_edt(~cs)
    return float(dc[qs].mean() + dq[cs].mean()) / 2
