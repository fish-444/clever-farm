function tilt = hfb_grade_tilt(d_cm, L) %#codegen
%HFB_GRADE_TILT LED bar 1/3 tilt command from bar height above the plant top (homefarm.A grade table).
%   d_cm = bar height above plant top = H - h_bar (cm). L = P.led.
%   Grades are checked from A down: first row with d >= grade_d_min_cm wins.
%   Returns -1 when the grade gives no tilt (grade E): the caller keeps the last command.
tilt = -1;
for i = 1:numel(L.grade_d_min_cm)
    if d_cm >= L.grade_d_min_cm(i)
        tilt = L.grade_tilt_deg(i);
        return
    end
end
end
