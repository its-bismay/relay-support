import { BrowserRouter, NavLink, Route, Routes, Navigate, useLocation, useNavigate } from "react-router-dom"
import { useEffect } from "react"
import { ArrowUpRight, Graph, Code } from "@phosphor-icons/react"
import { Button } from "@/components/ui/button"
import { Toaster } from "@/components/ui/sonner"
import Home from "@/pages/Home"
import Playground from "@/pages/Playground"

function Header() {
  const navigate = useNavigate()
  return <header className="sticky top-0 z-40 border-b bg-background/95 backdrop-blur-md">
    <div className="site-width flex h-16 items-center justify-between gap-4">
      <NavLink to="/" className="flex items-center gap-2.5" aria-label="Support Agent home">
        <span className="grid size-9 place-items-center rounded-xl bg-primary text-primary-foreground"><Graph size={22} weight="bold" /></span>
        <span className="font-heading text-lg font-semibold tracking-tight">support<span className="text-muted-foreground">agent</span></span>
      </NavLink>
      <nav className="flex items-center gap-4 sm:gap-7" aria-label="Main navigation">
        <NavLink to="/" className={({ isActive }) => `hidden text-sm font-semibold sm:block ${isActive ? "text-foreground" : "text-muted-foreground"}`}>Overview</NavLink>
        <Button className="h-9 rounded-lg px-4 font-semibold" onClick={() => navigate("/playground")}>Playground <ArrowUpRight className="size-4" /></Button>
      </nav>
    </div>
  </header>
}

function ScrollToTop() {
  const { pathname } = useLocation()
  useEffect(() => { window.scrollTo(0, 0) }, [pathname])
  return null
}

function App() {
  return <BrowserRouter>
    <ScrollToTop />
    <Header />
    <Routes>
      <Route path="/" element={<Home />} />
      <Route path="/playground" element={<Playground />} />
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
    <footer className="border-t">
      <div className="site-width flex flex-wrap items-center justify-between gap-3 py-6 text-sm text-muted-foreground">
        <span className="flex items-center gap-2 font-heading"><Graph size={18} /> supportagent</span>
        <span className="flex items-center gap-2"><Code size={17} /> A personal AI engineering project</span>
      </div>
    </footer>
    <Toaster theme="light" position="top-right" />
  </BrowserRouter>
}
export default App
