function M = hfb_m3_choose(T, allow_m1)
%HFB_M3_CHOOSE M3 schedule: per plant-height bin, the capture plan with the best score.
%   M = hfb_m3_choose(T, allow_m1)
%   T         table of candidate plans, columns plant_cm, mode (1 = M1-like single position, 2 = rail
%             plan), pass, score, n_fail, sigma_z_pass_cm (+ any plan columns, kept in the output)
%   allow_m1  true if the cameras can be rotated on the carriage (modes.m3_rotate_allowed); then mode-1
%             rows are candidates, otherwise only mode-2 rows
%   M         one row per plant height: the chosen row plus columns n_pass (passing candidates), why
%   Choice: highest score among passing plans; if none passes, the plan with the fewest failing rules,
%   then the lowest sigma_z (marked pass = 0). "Best within the searched ranges", not optimal.
if nargin < 2, allow_m1 = false; end
if ~allow_m1, T = T(T.mode == 2, :); end
hs = unique(T.plant_cm)';
M = table();
for hp = hs
    R = T(T.plant_cm == hp, :);
    npass = sum(R.pass == 1);
    if npass > 0
        P = R(R.pass == 1, :);
        [~, o] = sort(P.score, 'descend');
        P = P(o, :);
        pick = P(1, :);
        why = sprintf('best score %.3f of %d passing plans', pick.score, npass);
        if height(P) > 1
            why = sprintf('%s; runner-up mode %d score %.3f', why, P.mode(2), P.score(2));
        end
    else
        [~, o] = sortrows([R.n_fail, R.sigma_z_pass_cm]);
        pick = R(o(1), :);
        why = sprintf('no plan passes; fewest failing rules (%d)', pick.n_fail);
    end
    pick.n_pass = npass;
    pick.why = string(why);
    M = [M; pick]; %#ok<AGROW>
end
end
