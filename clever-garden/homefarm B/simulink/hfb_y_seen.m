function m = hfb_y_seen(yg, yc, Z, Ty, bc)
%HFB_Y_SEEN Mask over the y grid yg: seen by a camera at y = yc on the plane Z below the lens.
%   Seen = inside the footprint |v| <= Ty (v = (y - yc) / Z) and not behind an LED bar interval.
%   bc  rows [lo hi] of blocked v-intervals (hfb_geometry output g.blk(c, :, :), reshaped to 3x2).
%   Used by hfb_geometry (cross-lane coverage) and the capture-mode coverage maps.
v = (yg - yc) / Z;
m = abs(v) <= Ty;
for k = 1:size(bc, 1)
    if bc(k, 2) > bc(k, 1)
        m = m & ~(v > bc(k, 1) & v < bc(k, 2));
    end
end
end
