import { Navigate, Route, Routes } from "react-router";
import { RequireAuth } from "./components/RequireAuth";
import ChatLayout from "./components/ChatLayout";
import ChatEmpty from "./pages/ChatEmpty";
import Conversation from "./pages/Conversation";
import SignIn from "./pages/SignIn";
import SignUp from "./pages/SignUp";
import { useMe } from "./lib/auth";

function Home() {
  const { data: me, isLoading } = useMe();
  if (isLoading) {
    return <div className="grid min-h-dvh place-items-center text-zinc-400">Loading…</div>;
  }
  return <Navigate to={me ? "/chat" : "/signin"} replace />;
}

export default function App() {
  return (
    <Routes>
      <Route path="/" element={<Home />} />
      <Route path="/signin" element={<SignIn />} />
      <Route path="/signup" element={<SignUp />} />
      <Route
        path="/chat"
        element={
          <RequireAuth>
            <ChatLayout />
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
