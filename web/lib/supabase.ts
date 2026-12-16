import { createClient } from "@supabase/supabase-js";

// 공개 읽기 전용 키 (publishable). 브라우저에 노출돼도 되는 키이고, DB 쪽 RLS가 읽기만 허용한다.
// Vercel 환경 변수로 바꿀 수 있지만, 없으면 이 기본값을 쓴다.
const URL = process.env.SUPABASE_URL ?? "https://rgibmnyvvqnoteduszcr.supabase.co";
const KEY = process.env.SUPABASE_PUBLISHABLE_KEY ?? "sb_publishable_FnNNM7N7jU4XMZqncrVs2g_omaFBtMM";

export const supabase = createClient(URL, KEY, {
  auth: { persistSession: false, autoRefreshToken: false },
});
