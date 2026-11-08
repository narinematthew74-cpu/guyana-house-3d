"""Cached pixel-frame bookkeeping only; no inference or preprocessing changes."""
def cached_view(meta,crop_shape,gray_shape,probability_shape):
    """model_input is the full crop; gray may have an intermediate 2048 cap.

    f describes that cap, not the neural network's eventual 256-square fit.
    """
    if any(v<=0 for v in (*crop_shape[:2],*gray_shape[:2],*probability_shape[:2])):
        raise ValueError('Positive cached image dimensions required')
    cx,cy=meta['cx'],meta['cy']
    return {'crop':[cx,cy,cx+crop_shape[1],cy+crop_shape[0]],
        'nativePreparedToNetworkScale':meta['f']*probability_shape[0]/max(gray_shape[:2])}
