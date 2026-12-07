function s = hfb_modes_score(T, W)
%HFB_MODES_SCORE Score of capture-mode cases, min-max normalised over the passing cases of T.
%   s = hfb_modes_score(T, W)
%   T  table with columns pass, sigma_z_pass_cm, pair_overlap_top, stereo_cov_top, session_s,
%      cycle_actions, recal_events
%   W  weights: W.sigma_z, W.overlap, W.coverage, W.time (purpose_presets('top_height') times
%      modes.w_scale) and W.effort, W.recal (new terms)
%   Terms (1 = best): sigma_z low, overlap high, coverage high, session time low, calibration
%   effort low (human actions over one grow cycle), re-calibrations low. NaN for failing cases.
%   Normalise over the pool T: the caller passes all cases of one plant height, all modes together.
s = nan(height(T), 1);
k = T.pass == 1;
if ~any(k), return, end
nz = @(v) (v - min(v(k))) ./ max(max(v(k)) - min(v(k)), eps);
sc = W.sigma_z * (1 - nz(T.sigma_z_pass_cm)) + W.overlap * nz(T.pair_overlap_top) + ...
    W.coverage * nz(T.stereo_cov_top) + W.time * (1 - nz(T.session_s)) + ...
    W.effort * (1 - nz(T.cycle_actions)) + W.recal * (1 - nz(T.recal_events));
s(k) = sc(k);
end
