import AboutSection from '../../components/AboutSection.jsx'
import Footer from '../../components/Footer.jsx'
import HeroSection from '../../components/HeroSection.jsx'
import Navbar from '../../components/Navbar.jsx'

function Home() {
  return (
    <main className="min-h-screen bg-[#150A35] text-white">
      <Navbar />
      <HeroSection />
      <AboutSection />
      <Footer />
    </main>
  )
}

export default Home
