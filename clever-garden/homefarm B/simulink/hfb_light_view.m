function fig = hfb_light_view()
%HFB_LIGHT_VIEW Interactive floor-light heatmap of the empty bed: sliders for LED 1/3 tilt,
%   lens height and beam exponent m. Colour = E / mean E at tilt 0 for the same height and m.
%   Model: hfb_light_map.m (simulation, unvalidated).
here = fileparts(mfilename('fullpath'));
addpath(here);
P = hfb_params();
fig = uifigure('Name', 'Homefarm B - empty-bed floor light', 'Position', [100 100 1000 640]);
g = uigridlayout(fig, [5 3]);
g.RowHeight = {'1x', 40, 40, 40, 60}; g.ColumnWidth = {150, '1x', 60};
ax = uiaxes(g); ax.Layout.Row = 1; ax.Layout.Column = [1 3];
mk = @(row, label, lim, val, step) slider_row(g, row, label, lim, val, step);
[s_tilt, v_tilt] = mk(2, 'LED 1/3 tilt (deg)', [P.led.tilt_min_deg P.led.tilt_max_deg], 0, 0.5);
[s_h, v_h] = mk(3, 'lens above rail (cm)', [25 60], P.light.lens_above_rail_cm, 1);
[s_m, v_m] = mk(4, 'beam exponent m', [1 6], P.light.beam_m, 0.5);
info = uilabel(g, 'Text', '', 'FontName', 'Consolas'); info.Layout.Row = 5; info.Layout.Column = [1 3];
cb = [];
    function redraw(~, ~)
        Q = P; Q.light.beam_m = s_m.Value;
        H = s_h.Value; t = s_tilt.Value;
        e0 = hfb_light_map(Q, 0, H).stats.mean;
        L = hfb_light_map(Q, t, H);
        imagesc(ax, L.x, L.y, L.E / e0); axis(ax, 'xy', 'equal', 'tight'); clim(ax, [0 1.8]);
        colormap(ax, turbo);
        hold(ax, 'on');
        contour(ax, L.x, L.y, L.E / e0, 8, 'k', 'LineWidth', 0.4);
        for k = 1:3
            plot(ax, [Q.light.bar_x0_cm, Q.light.bar_x0_cm + Q.light.bar_len_cm], Q.geo.bar_y_cm(k) * [1 1], 'w-', 'LineWidth', 3);
        end
        hold(ax, 'off');
        if isempty(cb) || ~isvalid(cb), cb = colorbar(ax); cb.Label.String = 'E / mean E at tilt 0'; end
        xlabel(ax, 'x (cm, rail)'); ylabel(ax, 'y (cm)');
        title(ax, sprintf('tilt %.1f°, LED bars %.1f cm above rail (simulation, unvalidated)', t, L.z_bar_cm));
        tg = hfb_grade_tilt(H - Q.geo.h_bar_cm, Q.led);
        s = L.stats;
        info.Text = sprintf(['mean %.2f (vs tilt 0)   min/mean %.2f   min/max %.2f   CV %.2f\n' ...
            'zones front/centre/back = %.2f / %.2f / %.2f of bed mean   grade-rule tilt here: %g°   units: %s'], ...
            s.mean / e0, s.min_over_mean, s.min_over_max, s.cv, s.zone_mean / s.mean, tg, L.units);
        v_tilt.Text = sprintf('%.1f', t); v_h.Text = sprintf('%.0f', H); v_m.Text = sprintf('%.1f', s_m.Value);
    end
for s = [s_tilt s_h s_m], s.ValueChangedFcn = @redraw; end
redraw();
end

function [s, v] = slider_row(g, row, label, lim, val, step)
l = uilabel(g, 'Text', label); l.Layout.Row = row; l.Layout.Column = 1;
s = uislider(g, 'Limits', lim, 'Value', val); s.Layout.Row = row; s.Layout.Column = 2;
s.MajorTicks = lim(1):max(step * 10, (lim(2) - lim(1)) / 7):lim(2);
v = uilabel(g, 'Text', num2str(val)); v.Layout.Row = row; v.Layout.Column = 3;
end
