import { Navigate, Route, Routes } from "react-router-dom";
import Layout from "./components/Layout";
import About from "./pages/About";
import Admin from "./pages/Admin";
import Contact from "./pages/Contact";
import EpfoGuide from "./pages/EpfoGuide";
import Home from "./pages/Home";
import Privacy from "./pages/Privacy";
import RbiGuide from "./pages/RbiGuide";

export default function App() {
  return (
    <Layout>
      <Routes>
        <Route path="/" element={<Home />} />
        <Route path="/admin" element={<Admin />} />
        <Route path="/about" element={<About />} />
        <Route path="/privacy" element={<Privacy />} />
        <Route path="/contact" element={<Contact />} />
        <Route path="/guides/epfo-rejection-codes" element={<EpfoGuide />} />
        <Route path="/guides/rbi-30-day-rule" element={<RbiGuide />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </Layout>
  );
}
