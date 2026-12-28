import AboutSection from '../../components/AboutSection.jsx'
import Footer from '../../components/Footer.jsx'
import HeroSection from '../../components/HeroSection.jsx'
import Navbar from '../../components/Navbar.jsx'

function Home() {
  return (
    <main className="min-h-screen bg-[#070d1b] text-white">
      <Navbar />
      <HeroSection />
      <AboutSection />
      <Footer />
    </main>
  )
}

export default Home
