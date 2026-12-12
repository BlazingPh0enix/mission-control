import { Navigate, Route, Routes } from "react-router";
import { RequireAuth } from "./components/RequireAuth";
import { RequireKey } from "./components/RequireKey";
import ChatLayout from "./components/ChatLayout";
import ChatEmpty from "./pages/ChatEmpty";
import Conversation from "./pages/Conversation";
import Keys from "./pages/Keys";
import SignIn from "./pages/SignIn";
import SignUp from "./pages/SignUp";
import { useMe } from "./lib/auth";

function Home() {
  const { data: me, isLoading } = useMe();
  if (isLoading) {
    return <div className="grid min-h-dvh place-items-center text-zinc-400">Loading…</div>;
  }
  if (!me) return <Navigate to="/signin" replace />;
  return <Navigate to={me.has_openrouter_key || me.is_admin ? "/chat" : "/settings"}
                     replace />;
}

export default function App() {
  return (
    <Routes>
      <Route path="/" element={<Home />} />
      <Route path="/signin" element={<SignIn />} />
      <Route path="/signup" element={<SignUp />} />
      <Route
        path="/settings"
        element={
          <RequireAuth>
            <Keys />
          </RequireAuth>
        }
      />
      <Route
        path="/chat"
        element={
          <RequireAuth>
            <RequireKey>
              <ChatLayout />
            </RequireKey>
          </RequireAuth>
        }
      >
        <Route index element={<ChatEmpty />} />
        <Route path=":chatId" element={<Conversation />} />
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}
