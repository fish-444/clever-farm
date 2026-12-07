function stereo_layout_draw(frame_above_top, plant_h, off_x, off_y, fov_diag, P, m)
% Top view and 3D view of the bed and both camera views. Redraws only when inputs change.
% Frame: origin = bed corner at rail height, x long side, y short side, z up, cm.
persistent fig last
now_in = [frame_above_top plant_h off_x off_y fov_diag];
if ~isempty(fig) && isvalid(fig) && isequal(last, now_in)
    return
end
last = now_in;
if isempty(fig) || ~isvalid(fig)
    fig = figure('Name', 'Homefarm B stereo layout', 'NumberTitle', 'off', 'Position', [80 80 1100 520]);
end

P = P(:)';
res = P(1:2); bed = P(3:4);
plate_z = frame_above_top + plant_h;
f = hypot(res(1), res(2)) / 2 / tand(fov_diag / 2);
off = [abs(off_x) abs(off_y)];
cams = [bed / 2 - off; bed / 2 + off];
colors = [0.85 0.33 0.10; 0 0.45 0.74];
half_top = max(frame_above_top, 0.1) * res / 2 / f;
half_rail = plate_z * res / 2 / f;
bar_y = bed(2) / 2 + (P(8) - 0) * [-1 1];  % middle lamp bar clearance band

clf(fig);
ax = subplot(1, 2, 1, 'Parent', fig); hold(ax, 'on'); axis(ax, 'equal');
rectangle(ax, 'Position', [0 0 bed], 'LineWidth', 2);
lo = max([0 0], max(cams - half_top));
hi = min(bed, min(cams + half_top));
if all(hi > lo)
    rectangle(ax, 'Position', [lo, hi - lo], 'FaceColor', [0.47 0.67 0.19 0.35], 'EdgeColor', 'none');
end
rectangle(ax, 'Position', [0, bar_y(1), bed(1), bar_y(2) - bar_y(1)], 'FaceColor', [1 0.8 0 0.3], 'EdgeColor', 'none');
for c = 1:2
    rectangle(ax, 'Position', [cams(c, :) - half_top, 2 * half_top], 'EdgeColor', colors(c, :), 'LineWidth', 1.5);
    plot(ax, cams(c, 1), cams(c, 2), 'o', 'Color', colors(c, :), 'MarkerFaceColor', colors(c, :));
end
xlabel(ax, 'x (cm)'); ylabel(ax, 'y (cm)');
title(ax, sprintf(['Top view at plant top (z = %g cm): green = seen by both, yellow = middle lamp bar clearance\n' ...
    'frame %.0f cm above plant top, half-offsets (%.0f, %.0f) cm, baseline %.1f cm, FOV %.0f deg\n' ...
    'max disparity %.0f px, downscale %g, overlap top %.0f %% / rail %.0f %%\n' ...
    'sigma z top %.2f cm / rail %.2f cm, pass %d'], plant_h, frame_above_top, off(1), off(2), m(1), fov_diag, ...
    m(2), m(3), 100 * m(4), 100 * m(5), m(6), m(7), m(8)), 'FontSize', 9, 'FontWeight', 'normal');

ax3 = subplot(1, 2, 2, 'Parent', fig); hold(ax3, 'on'); axis(ax3, 'equal'); grid(ax3, 'on'); view(ax3, 35, 20);
bx = [0 bed(1) bed(1) 0]; by = [0 0 bed(2) bed(2)];
patch(ax3, bx, by, zeros(1, 4), [0.6 0.6 0.6], 'FaceAlpha', 0.5);
patch(ax3, bx, by, plant_h * ones(1, 4), [0.47 0.67 0.19], 'FaceAlpha', 0.25, 'EdgeColor', 'none');
plot3(ax3, [bx bx(1)], [by by(1)], plate_z * ones(1, 5), 'k-');  % upper frame
sx = [-1 1 1 -1]; sy = [-1 -1 1 1];
for c = 1:2
    gx = cams(c, 1) + sx * half_rail(1); gy = cams(c, 2) + sy * half_rail(2);
    patch(ax3, gx, gy, zeros(1, 4), colors(c, :), 'FaceAlpha', 0.1, 'EdgeColor', colors(c, :));
    for k = 1:4
        plot3(ax3, [cams(c, 1) gx(k)], [cams(c, 2) gy(k)], [plate_z 0], 'Color', colors(c, :));
    end
    plot3(ax3, cams(c, 1), cams(c, 2), plate_z, 'o', 'Color', colors(c, :), 'MarkerFaceColor', colors(c, :));
end
xlabel(ax3, 'x (cm)'); ylabel(ax3, 'y (cm)'); zlabel(ax3, 'z above rail (cm)');
title(ax3, 'Camera views down to the rail plane (green = plant top plane)');
drawnow limitrate
end
