import { LegalPage } from "@/components/legal-page";

export const metadata = { title: "개인정보 처리방침 (초안)" };

// Draft for the owner to review (and ideally a legal check). Facts from the code (2026-12-10);
// [소유자 입력: …] marks what only the owner knows. No company details are invented here.
export default function PrivacyPage() {
  return (
    <LegalPage title="개인정보 처리방침">
      <p>
        [소유자 입력: 운영자 이름] (이하 &quot;운영자&quot;)는 CLEVER-GREEN (이하 &quot;서비스&quot;) 이용자의 개인정보를 아래와 같이 처리합니다.
      </p>

      <h2>1. 처리하는 개인정보와 목적</h2>
      <table>
        <thead>
          <tr>
            <th>항목</th>
            <th>목적</th>
            <th>받는 방법</th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <td>카카오 회원번호</td>
            <td>로그인, 탈퇴 때 카카오 연결 끊기</td>
            <td>카카오 로그인 (필수)</td>
          </tr>
          <tr>
            <td>카카오 닉네임</td>
            <td>서비스 안에서 이름 대신 표시</td>
            <td>카카오 로그인 (동의 항목)</td>
          </tr>
          <tr>
            <td>이용자가 만든 장소·식물 정보, 사진, 분석 결과와 수정 내역</td>
            <td>식물 등록과 관리 기능 제공</td>
            <td>이용자가 직접 입력·촬영</td>
          </tr>
          <tr>
            <td>접속 기록(IP 주소, 접속 시각 등)</td>
            <td>보안, 오류 확인</td>
            <td>서비스 이용 중 자동 생성 (호스팅 업체 로그)</td>
          </tr>
        </tbody>
      </table>
      <p>이메일, 전화번호, 프로필 사진, 생일, 성별은 받지 않습니다. 올리는 사진은 크기를 줄여 다시 저장하므로 사진 속 위치 정보(EXIF)는 저장되지 않습니다.</p>

      <h2>2. 보관 기간</h2>
      <p>탈퇴할 때까지 보관하고, 탈퇴하면 바로 지웁니다 (휴지통에 있는 것 포함). 법령에 따로 보관 의무가 있으면 그 기간만 보관합니다. [소유자 확인: 해당 법령 여부]</p>

      <h2>3. 처리를 맡기는 곳 (처리위탁)</h2>
      <table>
        <thead>
          <tr>
            <th>업체</th>
            <th>맡기는 일</th>
            <th>위치</th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <td>Supabase Inc.</td>
            <td>데이터베이스, 사진 저장, 로그인 처리</td>
            <td>서버: 대한민국 서울 지역</td>
          </tr>
          <tr>
            <td>Vercel Inc.</td>
            <td>웹 화면 제공</td>
            <td>[소유자 확인: 함수 지역 서울(icn1), 그 밖의 처리 위치]</td>
          </tr>
          <tr>
            <td>Google LLC (Google Cloud)</td>
            <td>사진 분석 (저장하지 않음)</td>
            <td>[소유자 입력: Cloud Run 지역]</td>
          </tr>
          <tr>
            <td>(주)카카오</td>
            <td>로그인</td>
            <td>대한민국</td>
          </tr>
        </tbody>
      </table>
      <p>[소유자 확인: 해외 업체로의 이전 고지(국외 이전)가 필요한지 — 법률 검토 권장]</p>

      <h2>4. 이용자의 권리</h2>
      <ul>
        <li>보기·고치기: 앱 화면에서 직접 할 수 있습니다.</li>
        <li>내려받기: 계정 화면의 &quot;내 데이터 내려받기&quot;.</li>
        <li>지우기: 계정 화면의 &quot;회원 탈퇴&quot; — 모든 정보와 사진을 바로 지우고 카카오 연결을 끊습니다.</li>
        <li>그 밖의 요청은 아래 연락처로 해 주세요.</li>
      </ul>

      <h2>5. 쿠키</h2>
      <p>로그인을 유지하는 쿠키만 씁니다. 광고나 방문 분석용 쿠키는 쓰지 않습니다.</p>

      <h2>6. 안전 조치</h2>
      <ul>
        <li>모든 연결은 암호화(HTTPS)됩니다.</li>
        <li>데이터베이스에서 이용자마다 자기 정보만 읽고 쓸 수 있게 막아 두었습니다.</li>
        <li>관리용 비밀 키는 서버에만 두고 화면으로 보내지 않습니다.</li>
      </ul>

      <h2>7. 만 14세 미만</h2>
      <p>[소유자 입력: 만 14세 미만 가입을 받을지, 받는다면 법정대리인 동의 방법]</p>

      <h2>8. 개인정보 보호책임자</h2>
      <p>[소유자 입력: 이름, 이메일 또는 연락처]</p>

      <h2>9. 바뀔 때</h2>
      <p>이 방침이 바뀌면 시행 7일 전에 서비스 안에서 알립니다. [소유자 확인]</p>
      <p>시행일: [소유자 입력: 날짜]</p>
    </LegalPage>
  );
}
