function e = hfb_pose_error(mode, g, G, baseline, fpair, sigma_match_cm, s_y, marker_corrected)
%HFB_POSE_ERROR Effect of pose noise on disparity (px) and depth (cm) at the plant top.
%   e = hfb_pose_error(mode, g, G, baseline, fpair, sigma_match_cm, s_y, marker_corrected)
%   mode 1 (M1, fixed cameras): extrinsics are fixed, only drift of the relative rotation,
%        G.fixed_drift_deg. No stop error. Marker correction changes nothing (nothing to correct).
%   mode 2 (M2/M3, timed rail): two stops give the along-rail baseline dx.
%        Without marker correction: stop position sd G.pos_err_sd_mm per stop and rotation repeatability
%        G.rail_rot_sd_deg per stop. With it: residual G.marker_pose_sd_mm and G.marker_pose_sd_deg.
%        The two stops are independent, so the relative error is sqrt(2) times the per-stop sd.
%   Rotation error is taken in the worst direction (a shift along the baseline): disparity error
%   fpair * tan(delta) px at full resolution; depth error Z^2 tan(delta) / baseline (cm).
%   Baseline error sigma_b: depth error Z * sigma_b / baseline.
%   e.disp_err_px     pose disparity error, full resolution (px)
%   e.depth_err_cm    pose depth error (cm)
%   e.sigma_total_cm  sqrt(matching sigma^2 + pose depth error^2) (cm)
Z = g.Z_top;
if mode == 1
    d = deg2rad(G.fixed_drift_deg);
    sb = 0;
else
    if marker_corrected
        sb = sqrt(2) * G.marker_pose_sd_mm / 10;
        d = sqrt(2) * deg2rad(G.marker_pose_sd_deg);
    else
        sb = sqrt(2) * G.pos_err_sd_mm / 10;
        d = sqrt(2) * deg2rad(G.rail_rot_sd_deg);
    end
end
disp_rot = fpair * tan(d);
disp_base = fpair * sb / Z;
e.disp_err_px = hypot(disp_rot, disp_base);
depth_rot = Z^2 * tan(d) / baseline;
depth_base = Z * sb / baseline;
e.depth_err_cm = hypot(depth_rot, depth_base);
e.sigma_total_cm = hypot(sigma_match_cm, e.depth_err_cm);
end
