import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { Layout } from "./components/Layout";
import { DataEntryPage } from "./pages/DataEntry";
import { ValidatePage } from "./pages/Validate";
import { GeneratePage } from "./pages/Generate";
import { ViewerPage } from "./pages/Viewer";
import { OptimizerPage } from "./pages/Optimizer";
import { AbsencePage } from "./pages/Absence";
import { BenchmarkPage } from "./pages/Benchmark";
import { LoginPage } from "./pages/Login";

export default function App() {
  return (
    <BrowserRouter>
      <Layout>
        <Routes>
          <Route path="/" element={<DataEntryPage />} />
          <Route path="/validate" element={<ValidatePage />} />
          <Route path="/generate" element={<GeneratePage />} />
          <Route path="/viewer" element={<ViewerPage />} />
          <Route path="/optimizer" element={<OptimizerPage />} />
          <Route path="/absence" element={<AbsencePage />} />
          <Route path="/benchmark" element={<BenchmarkPage />} />
          <Route path="/login" element={<LoginPage />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </Layout>
    </BrowserRouter>
  );
}
