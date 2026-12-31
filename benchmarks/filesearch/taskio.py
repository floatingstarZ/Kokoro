"""Only blind task text and the official output contract enter here, after retrieval."""
from reader import prompt
def user_task(row,body):
    q=row['q']
    msg,schema=prompt(row,body,'standard')
    kind='answer'
    if 'choice' in schema['properties']:kind='choice'
    if q['query'].rstrip().endswith('label:') and 'numerical label' in q['query'].lower():
        # Treat the supplied prefix as already present in the transcript. The model, not a post-hoc parser, emits the field value.
        msg='Labeled historical examples:\n'+body+'\n\nComplete the numerical label of this query. The literal prefix label: is supplied below. Give only the digits as a string in answer.\n'+q['retrieval']+'\nlabel:'
        kind='numeric'
    return msg,schema,kind
