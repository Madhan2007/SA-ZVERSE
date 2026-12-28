import { useContext } from 'react'
import ParticipantRegistrationContext from './participantRegistrationContext.js'

function useParticipantRegistration() {
  const context = useContext(ParticipantRegistrationContext)

  if (!context) {
    throw new Error('useParticipantRegistration must be used within its provider.')
  }

  return context
}

export default useParticipantRegistration
