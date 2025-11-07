# Loggy Development TODO

## Testing Requirements Before Launch

### High Priority - Service Description Feature
**Test Case**: Verify that service name recognition works WITHOUT descriptions
- Add a service with a custom name (e.g., "testies") but NO description
- Submit query: "check testies logs" or "what's wrong with testies"
- **Expected**: AI should recognize "testies" as a valid service and load its logs
- **Current Concern**: User suspects name matching might depend on descriptions (it shouldn't)

**Implementation Notes**:
- Service names are validated against `InferenceService.available_services` list
- This list comes from `monitored_services` table in database
- Descriptions are passed to Haiku as CONTEXT only ("testies: [description]")
- Name matching should work via the available services list, NOT descriptions

**If Test Fails**:
- Check that service names are being passed correctly to inference
- Verify Haiku prompt includes service names in the "Available Services" section
- Ensure inference validates services against the database list

### Phase Completion Testing
- [ ] Test all UI flows for adding/editing services
- [ ] Test service description generation (async background task)
- [ ] Test manual description editing
- [ ] Verify Docker discovery fully removed (no socket access)
- [ ] Test inference with services that have NO descriptions
- [ ] Test inference with services that DO have descriptions

## Known Issues
None currently

## Future Enhancements
- Consider adding service name aliases/synonyms for better recognition
- Allow users to specify keywords/tags for services beyond descriptions
