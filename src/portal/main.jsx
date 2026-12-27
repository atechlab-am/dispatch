import React from "react";
import ReactDOM from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import PortalApp from "./PortalApp.jsx";
import ErrorBoundary from "../ErrorBoundary.jsx";
import "../mobile.css";

ReactDOM.createRoot(document.getElementById("root")).render(
  <React.StrictMode>
    <BrowserRouter>
      <ErrorBoundary><PortalApp /></ErrorBoundary>
    </BrowserRouter>
  </React.StrictMode>
);
