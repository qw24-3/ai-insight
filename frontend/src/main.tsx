import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import { Layout } from './components/Layout'
import { Dashboard } from './pages/Dashboard'
import { ProductDetailPage } from './pages/ProductDetailPage'
import { Products } from './pages/Products'
import { KnowledgeBase } from './pages/KnowledgeBase'
import { DataAssistant } from './pages/DataAssistant'
import { DataImport } from './pages/DataImport'
import './styles.css'

createRoot(document.getElementById('root')!).render(
  <StrictMode><BrowserRouter><Routes>
    <Route element={<Layout />}>
      <Route path="/" element={<Dashboard />} />
      <Route path="/products" element={<Products />} />
      <Route path="/products/:id" element={<ProductDetailPage />} />
      <Route path="/knowledge" element={<KnowledgeBase />} />
      <Route path="/assistant" element={<DataAssistant />} />
      <Route path="/import" element={<DataImport />} />
      <Route path="*" element={<Navigate to="/" replace />} />
    </Route>
  </Routes></BrowserRouter></StrictMode>,
)
