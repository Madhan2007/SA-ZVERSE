import { useState } from 'react'
import ParticipantRegistrationContext from './participantRegistrationContext.js'

const createInitialTeamDetails = () => ({
  teamName: '',
  teamSize: '1',
  collegeName: '',
  department: '',
  leaderName: '',
  leaderEmail: '',
  leaderPhone: '',
  members: [],
})

const createInitialProjectDetails = () => ({
  projectTitle: '',
  domain: '',
  problemStatement: '',
  objectives: '',
  architectureImage: null,
  technologies: '',
  demoVideo: null,
  demoVideoUrl: '',
  githubUrl: '',
  websiteUrl: '',
  documentation: null,
  supportingFiles: [],
})

function ParticipantRegistrationProvider({ children }) {
  const [teamDetails, setTeamDetails] = useState(createInitialTeamDetails)
  const [projectDetails, setProjectDetails] = useState(createInitialProjectDetails)
  const [teamDetailsComplete, setTeamDetailsComplete] = useState(false)
  const [teamId, setTeamId] = useState('')

  const resetRegistration = () => {
    setTeamDetails(createInitialTeamDetails())
    setProjectDetails(createInitialProjectDetails())
    setTeamDetailsComplete(false)
    setTeamId('')
  }

  return (
    <ParticipantRegistrationContext.Provider
      value={{
        teamDetails,
        setTeamDetails,
        projectDetails,
        setProjectDetails,
        teamDetailsComplete,
        setTeamDetailsComplete,
        teamId,
        setTeamId,
        resetRegistration,
      }}
    >
      {children}
    </ParticipantRegistrationContext.Provider>
  )
}

export default ParticipantRegistrationProvider
