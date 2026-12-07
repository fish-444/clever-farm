function L = hfb_light_map(P, tilt13_deg, lens_above_rail_cm)
%HFB_LIGHT_MAP Irradiance on the empty bed floor from LED bars 1-3 (no plants, no shadows).
%   L = hfb_light_map(P)                       tilt 0, lens height P.light.lens_above_rail_cm
%   L = hfb_light_map(P, tilt13_deg, lens_cm)
%   Model (unvalidated, prompt 2026-11-19 sec 4.7 "simple model"):
%     - each bar = line source along x (P.light.bar_x0_cm .. + bar_len_cm) at y = P.geo.bar_y_cm,
%       height z_bar = lens - P.geo.h_bar_cm, cut into n_seg point emitters
%     - emitter intensity I = I0 cos^m(angle from the bar face normal), 0 behind the face;
%       I0 = flux_seg (m+1) / (2 pi) so each bar emits its flux into the half space
%     - face normal of bar 1 (y = 0) turned by +tilt toward +y, bar 3 by -tilt, bar 2 straight down
%     - irradiance on the floor (z = floor_z_cm, normal up): E = sum I cos(incidence) / r^2
%     - no reflections, no carriage or rail shadow, no plants
%   Units: if P.light.ppf_umol_s_per_bar > 0, E is PPFD in umol m^-2 s^-1; otherwise E is
%   relative (flux per bar = 1, per cm^2). L.E (ny x nx), L.x, L.y (cm), L.stats.
if nargin < 2 || isempty(tilt13_deg), tilt13_deg = 0; end
if nargin < 3 || isempty(lens_above_rail_cm), lens_above_rail_cm = P.light.lens_above_rail_cm; end
Q = P.light;
z_bar = lens_above_rail_cm - P.geo.h_bar_cm;
dz = z_bar - Q.floor_z_cm;
if dz <= 0, error('hfb_light_map:height', 'LED bars (%.1f cm) not above the floor', z_bar); end
x = 0:Q.grid_cm:P.geo.bed_x_cm;
y = 0:Q.grid_cm:P.geo.bed_y_cm;
[X, Y] = meshgrid(x, y);
ds = Q.bar_len_cm / Q.n_seg;
xs = reshape(Q.bar_x0_cm + ds * ((1:Q.n_seg) - 0.5), 1, 1, []);
m = Q.beam_m;
if Q.ppf_umol_s_per_bar > 0
    flux = Q.ppf_umol_s_per_bar; unit_scale = 1e4;   % per cm^2 -> per m^2
    units = 'umol m^-2 s^-1';
else
    flux = 1; unit_scale = 1; units = 'relative (bar flux = 1, per cm^2)';
end
tilts = [tilt13_deg, 0, -tilt13_deg];
E = zeros(size(X));
Ebar = zeros([size(X), 3]);
for k = 1:3
    n = [0, sind(tilts(k)), -cosd(tilts(k))];        % face normal (y, z components used)
    I0 = flux * Q.bar_power_rel(k) / Q.n_seg * (m + 1) / (2 * pi);
    vx = X - xs; vy = Y - P.geo.bar_y_cm(k); vz = -dz;  % emitter -> floor point
    r2 = vx.^2 + vy.^2 + vz^2;
    r = sqrt(r2);
    c_emit = (n(2) * vy + n(3) * vz) ./ r;
    c_emit(c_emit < 0) = 0;
    c_inc = dz ./ r;
    Ek = sum(I0 * c_emit.^m .* c_inc ./ r2, 3) * unit_scale;
    Ebar(:, :, k) = Ek;
    E = E + Ek;
end
L = struct('E', E, 'E_bar', Ebar, 'x', x, 'y', y, 'units', units, 'tilt13_deg', tilt13_deg, ...
    'lens_above_rail_cm', lens_above_rail_cm, 'z_bar_cm', z_bar, 'stats', light_stats(E, y, Q));
end

function s = light_stats(E, y, Q)
v = E(:);
s.mean = mean(v); s.min = min(v); s.max = max(v);
s.min_over_mean = s.min / s.mean;                      % uniformity U0
s.min_over_max = s.min / s.max;
s.cv = std(v) / s.mean;
zy = Q.zones_y_cm;
s.zone_mean = zeros(1, numel(zy) - 1);
for i = 1:numel(zy) - 1
    rows = y >= zy(i) & y <= zy(i + 1);
    s.zone_mean(i) = mean(E(rows, :), 'all');
end
end
