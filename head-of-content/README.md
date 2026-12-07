# Head of Content 스킬

출처: [bradautomates/head-of-content](https://github.com/bradautomates/head-of-content) (MIT 라이선스, `LICENSE` 참고)

인스타그램, 틱톡, 유튜브, X에서 반응 좋은 게시물을 찾고, 영상의 훅과 구성을 AI로 분석해서 콘텐츠 계획을 만들어 주는 스킬 모음이에요.

## 들어 있는 것
- `.claude/skills/` : 스킬 6개 (instagram-research, tiktok-research, youtube-research, x-research, video-content-analyzer, content-planner)
- `.claude/context/` : 분석할 계정 목록 (여기에 참고할 계정을 적어요)
- `head-of-content/*.skill` : Claude 데스크톱 앱에 올리는 스킬 파일 (설정 → 기능 → 스킬 → 스킬 추가)

## 쓰기 전에 필요한 것
1. API 키 3개: Apify(인스타·틱톡·X), TubeLab(유튜브), Google Gemini(영상 분석)
2. 저장소 맨 위의 `.env.example`을 `.env`로 복사하고 키를 적기 (`.env`는 깃에 올라가지 않아요)
3. 파이썬 패키지: `pip install apify-client google-genai requests python-dotenv`
